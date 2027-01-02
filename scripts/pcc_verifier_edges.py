"""Count indexed successor reads by the self verifier, without timing the probe.

Run as a single-process host diagnostic under run_process_tree_sample.py.
With no files, compare equal-width switches with and without PHI users.
"""

import argparse
import hashlib
import json
from pathlib import Path
from unittest.mock import patch

from pcc.backend.self_backend_indexed_codec import decode_indexed_module_file
from pcc.backend.self_backend_kernel import IndexedFunctionKernel, get_indexed_function_kernel
from pcc.backend.self_backend_parse import parse_self_backend_module
from pcc.backend.self_backend_verify import verify_parsed_module


def wide_switch(width, *, phis):
    """One default and width - 1 cases. Every edge has its own target."""
    if width < 2:
        raise ValueError("need at least two switch targets")
    cases = " ".join(f"i64 {i}, label %b{i}" for i in range(1, width))
    lines = [
        'target triple = "arm64-apple-darwin"',
        "define i64 @wide(i64 %tag) {",
        "entry:",
        f"  switch i64 %tag, label %b0 [ {cases} ]",
    ]
    for i in range(width):
        lines.append(f"b{i}:")
        if phis:
            lines.append(f"  %v{i} = phi i64 [ {i}, %entry ]")
        lines.append("  ret i64 " + (f"%v{i}" if phis else str(i)))
    return parse_self_backend_module("\n".join([*lines, "}", ""]))


def measure(module):
    """Count only reads during verification. Inspect graph shape separately."""
    reads = 0
    successor = IndexedFunctionKernel.cfg_successor_id

    def counted(kernel, block_id, successor_index):
        nonlocal reads
        reads += 1
        return successor(kernel, block_id, successor_index)

    with patch.object(IndexedFunctionKernel, "cfg_successor_id", counted):
        verify_parsed_module(module)

    blocks = edges = unique_edges = widest = phi_blocks = 0
    for func in module.functions:
        kernel = get_indexed_function_kernel(func)
        blocks += len(kernel.block_names)
        for source in range(len(kernel.block_names)):
            count = kernel.cfg_successor_count(source)
            distinct = len({successor(kernel, source, i) for i in range(count)})
            edges += count
            unique_edges += distinct
            widest = max(widest, distinct)
            phi_blocks += int(kernel.block_phi_fact(source).second > 0)
    return dict(functions=len(module.functions), blocks=blocks, edges=edges,
                unique_edges=unique_edges, widest=widest, phi_blocks=phi_blocks,
                successor_reads=reads)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("inputs", type=Path, nargs="*", help="direct indexed module files")
    args = parser.parse_args(argv)
    if not args.inputs:
        for width in (16, 64, 256):
            for phis in (False, True):
                counts = measure(wide_switch(width, phis=phis))
                print(json.dumps(dict(width=width, phis=phis, **counts)))
    for path in args.inputs:
        with path.open("rb") as stream:
            digest = hashlib.file_digest(stream, "sha256").hexdigest()
        counts = measure(decode_indexed_module_file(str(path)))
        print(json.dumps(dict(module=path.name, sha256=digest, **counts)))


if __name__ == "__main__":
    main()
