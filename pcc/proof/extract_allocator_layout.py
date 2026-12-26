"""Check the allocator layout read by the source-bound proofs."""
import ast

from pcc.proof.extract_root_transfer import normalized, validate_bindings


PREFIX_LAYOUT = {
    "OBJECT_PREFIX_LEGACY": 48,
    "OBJECT_PREFIX_COMPACT": 32,
    "SPAN_PREFIX_OFFSET": 120,
}

# _span_new_layout initializes six fixed words followed by ten named
# words. A changed offset can clobber the kind or base at 0 or 16 even
# when the function body and the release-store itself are unchanged.
DESCRIPTOR_LAYOUT = {
    **PREFIX_LAYOUT,
    "SPAN_NODE_RECORDS_OFFSET": 48,
    "SPAN_RECORD_NEXT_OFFSET": 56,
    "SPAN_FREE_HEAD_OFFSET": 64,
    "SPAN_LIST_NEXT_OFFSET": 72,
    "SPAN_LIST_PREV_OFFSET": 80,
    "SPAN_LIST_OFFSET": 88,
    "SPAN_PARTIAL_MASK": 96,
    "SPAN_TRIM_NEXT": 104,
    "SPAN_TRIM_QUEUED": 112,
    "SPAN_BYTES": 128,
}


def validate_layout(tree, bindings, layout):
    """Require one direct literal declaration and no other writes to each name."""
    validate_bindings(tree, {**bindings, **{name: ("other", name) for name in layout}})
    declarations = {
        node.targets[0].id: node
        for node in tree.body
        if isinstance(node, ast.Assign) and len(node.targets) == 1
        and isinstance(node.targets[0], ast.Name)
    }
    for name, value in layout.items():
        expected = ast.parse(f"{name} = {value}").body[0]
        if name not in declarations or normalized(declarations[name]) != normalized(expected):
            raise ValueError("unsupported allocator layout for " + name)
