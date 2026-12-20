"""Check selected modules using the self-compile workers' complete export pass."""

from __future__ import annotations

from pathlib import Path
from tempfile import TemporaryDirectory

from pcc.frontends.python import pipeline, pipeline_context
from pcc.frontends.python.pipeline_frontend_workers import SOURCE_WORKER_MODULES_PER_CHUNK

# These workers emit only exports and syntax trees. On a 1 GiB diagnostic
# run, repeated interpreter startup for eight-source batches dominates
# several small modules. Admission still uses every actual source size.
EXPORT_BATCH_SIZE = 4 * SOURCE_WORKER_MODULES_PER_CHUNK


def _selected_bodies(ast_dir, selected):
    for index, name in selected:
        path = ast_dir / f"module_{index}.json"
        tree = pipeline._read_py_ast_wire(str(path))
        if tree.name != name:
            raise ValueError(f"worker AST for {name!r} belongs to {tree.name!r}")
        yield tree
        del tree


def check_selected(
    src_paths, module_names, wanted, *, jobs, ir_scaffold_mode, emit_ir_dir=None,
    entry_module=None,
):
    """Keep body-derived facts from every source, loading selected bodies in order."""
    if len(src_paths) != len(module_names) or len(set(module_names)) != len(module_names):
        raise ValueError("expected one source per distinct module")
    if jobs < 1:
        raise ValueError("at least one export worker is required")
    requested = set(wanted)
    missing = requested.difference(module_names)
    if missing:
        raise ValueError(f"unknown contextual modules: {sorted(missing)}")
    if not requested:
        return {}
    selected = [(i, name) for i, name in enumerate(module_names) if name in requested]
    names = [name for _, name in selected]
    if entry_module is None:
        entry_module = module_names[0]
    inits = pipeline._order_module_inits(src_paths, module_names, entry_module)
    prefix = pipeline._python_frontend_worker_command_prefix()
    if not prefix:
        raise RuntimeError("no frontend worker for the contextual fallback check")
    width = EXPORT_BATCH_SIZE
    chunks = [
        list(range(start, min(start + width, len(module_names))))
        for start in range(0, len(module_names), width)
    ]
    with TemporaryDirectory(prefix="pcc-contextual-") as tmp:
        ast_dir = Path(tmp) / "ast"
        ast_dir.mkdir()
        path = pipeline._build_python_frontend_shared_exports_parallel(
            tmp, src_paths, module_names, chunks, prefix,
            entry_module=entry_module, sibling_inits=inits,
            ir_scaffold_mode=ir_scaffold_mode, verbose=False,
            max_parallel=jobs, oversized_chunk_count=0, safe_parallel=jobs,
            ast_dir=str(ast_dir),
        )
        exports, derived = pipeline._read_native_exports_wire(path)
        if set(exports) != set(module_names):
            raise ValueError("incomplete contextual export graph")
        return pipeline_context._contextual_counts_from_exports(
            src_paths, module_names, names, _selected_bodies(ast_dir, selected), names,
            exports, derived, entry_module, inits, ir_scaffold_mode, emit_ir_dir,
        )
