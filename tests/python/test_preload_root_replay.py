"""Root exclusion reuses only resolver actions with identical checked inputs."""
import json
import random

import pytest

from pcc.frontends.python import type_infer as ti


def cls(name, owner, fields=(), bases=()):
    return {
        "kind": "class", "class_name": name, "owning_module": owner,
        "field_names": tuple(x[0] for x in fields),
        "field_types": tuple(fields), "base_names": tuple(bases),
        "methods": (),
    }


def ref(name, owner=""):
    return ("class", name, owner, (), ())


def exports():
    # Deliberately mix duplicate owners, two aliases in one module, a
    # re-export whose defining module disappears, mutually recursive
    # references, late/early bare bindings, and qualified negative lookups.
    a = cls("A", "alpha", (("next", ref("B", "beta")),))
    b = cls("B", "beta", (("prev", ref("A", "alpha")),))
    hidden = cls("Hidden", "alpha", (("v", ("str",)),))
    return {
        "alpha": {
            "A": a, "Shared": cls("Shared", "alpha", (("x", ("int", 64, True)),)),
            "Hidden": hidden, "AliasHidden": hidden,
            "noise": {"kind": "constant", "value": 1},
        },
        "beta": {
            "Shared": cls("Shared", "beta", (("a", ref("A", "alpha")),)),
            "B": b,
            "Before": cls("Before", "beta", (("v", ref("Late")),)),
        },
        "alias": {"A": a, "HideAlias": hidden},
        "gamma": {
            "Shared": cls("Shared", "gamma", (), ("alpha.A",)),
            "Late": cls("Late", "gamma", (("name", ("str",)),)),
            "Qualified": cls("Qualified", "gamma", (
                ("value", ("list", ref("A", "alpha"))),
                ("mapping", ("dict", ("str",), ref("B", "beta"))),
                ("tuple", ("tuple", (ref("Missing", "alpha"), ref("Late")))),
            ), ("alpha.A",)),
        },
        "delta": {
            "After": cls("After", "delta", (("late", ref("Late")),)),
            "Twin": cls("Twin", "delta", (), ("beta.B",)),
        },
        "epsilon": {
            "Twin": cls("Twin", "epsilon", (("n", ("int", 64, True)),)),
            "Only": cls("Only", "epsilon", (("base", ref("Missing", "alpha")),)),
        },
        "empty": {},
    }


def assert_exact(graph):
    global_preload, roots, by = ti._preload_index_plan(graph)
    plan = {}
    assert ti.build_unique_external_class_preload(graph, plan) == global_preload
    baseline = {}
    candidate = {}
    for root in graph:
        baseline[root] = ti.preload_root_delta(graph, root, by)
        candidate[root] = ti.preload_root_delta(graph, root, by, plan)
        assert json.dumps(candidate[root]) == json.dumps(baseline[root]), root
    expected = ti.assemble_preload_index(graph, global_preload, roots, baseline)
    actual = ti.build_unique_external_class_preload_index(graph)
    assert json.dumps(actual) == json.dumps(expected)


def test_replay_exact_on_aliases_duplicate_roots_and_recursive_types():
    assert_exact(exports())


@pytest.mark.parametrize("seed", range(12))
def test_replay_exact_under_module_and_binding_order(seed):
    rng = random.Random(seed)
    graph = exports()
    modules = list(graph)
    rng.shuffle(modules)
    shuffled = {}
    for name in modules:
        entries = list(graph[name].items())
        rng.shuffle(entries)
        shuffled[name] = dict(entries)
    assert_exact(shuffled)


def test_replay_plan_cannot_cross_graph_identity():
    graph = exports()
    plan = {}
    preload = ti.build_unique_external_class_preload(graph, plan)
    by = ti.preload_global_by_key(preload)
    with pytest.raises(ValueError, match="different exports"):
        ti.preload_root_delta(dict(graph), "alpha", by, plan)


def assert_sparse_exact(graph):
    global_preload, _, by = ti._preload_index_plan(graph)
    sparse_by, _, sparse = ti._build_worker_sparse_preload(graph)
    assert list(sparse_by.items()) == list(by.items())
    for root in graph:
        expected = ti.preload_root_delta(graph, root, by)
        actual = ti._sparse_preload_root_delta(graph, root, sparse)
        assert actual is not None, root
        assert json.dumps(actual) == json.dumps(expected), root
    assert ti._sparse_preload_root_delta(graph, "empty", sparse) == ((), ())


@pytest.mark.parametrize("seed", range(12))
def test_sparse_worker_ordered_delta_matches_independent_dense_root(seed):
    graph = exports()
    rng = random.Random(seed)
    modules = list(graph)
    rng.shuffle(modules)
    shuffled = {}
    for name in modules:
        entries = list(graph[name].items())
        rng.shuffle(entries)
        shuffled[name] = dict(entries)
    assert_sparse_exact(shuffled)


def test_sparse_worker_plan_requires_exact_export_owner():
    graph = exports()
    _, _, plan = ti._build_worker_sparse_preload(graph)
    assert ti._sparse_preload_root_delta(dict(graph), "alpha", plan) is None


@pytest.mark.parametrize("lookup", ["direct", "canonical", "absent", "wrong_owner"])
@pytest.mark.parametrize("sparse", [False, True])
def test_preload_tracks_annotation_alias_lookups_in_order(lookup, sparse):
    ctx = ti._InferCtx(ti.Module(name="consumer", body=()), external_exports={})
    ctx.annotation_module_bindings["m"] = "pkg"
    ty = ti._make_class_type("Item", "m.data", (), ())
    canonical = ti._make_class_type("Item", "pkg.data", (("value", ti.TYPE_STR),), ())
    unrelated = ti._make_class_type("Item", "other", (), ())
    ctx.class_types["Item"] = unrelated
    if lookup == "direct":
        ctx.class_types["m.data.Item"] = canonical
    elif lookup == "canonical":
        ctx.class_types["pkg.data.Item"] = canonical
    elif lookup == "wrong_owner":
        ctx.class_types["pkg.data.Item"] = unrelated

    reads = []

    class Probe:
        def get_class(self, key):
            reads.append(key)
            return ctx.class_types.get(key)

    step = ti._PreloadReplayStep("consumer", {})
    expected = ctx.resolve_type_refs(ty)
    result = ti._resolve_preload_type_refs(ctx, ty, step, Probe() if sparse else None)
    assert result == expected
    assert ti._class_type_module(result) == "pkg.data"
    assert (result is canonical) == (lookup in ("direct", "canonical"))
    keys = ["m.data.Item"] if lookup == "direct" else ["m.data.Item", "pkg.data.Item"]
    assert list(step.class_reads) == keys
    for key in keys:
        assert step.class_reads[key] is ctx.class_types.get(key)
    assert reads == (keys if sparse else [])


def test_sparse_worker_ordinary_context_override_remains_owned(monkeypatch):
    calls = []

    class CustomCtx(ti._InferCtx):
        def resolve_type_refs(self, ty):
            calls.append(ty)
            return super().resolve_type_refs(ty)

    graph = exports()
    ctx = CustomCtx(ti.Module(name="", body=()), external_exports=graph)
    bare = ti._make_class_type("MissingName", "", (), ())
    ctx.resolve_type_refs(ti._make_list_type(bare))
    assert len(calls) == 2

    def forbidden_private(*args, **kwargs):
        raise AssertionError("ordinary context entered worker-only resolver")

    monkeypatch.setattr(ti, "_preload_class_type_from_export", forbidden_private)
    ti._preload_unique_external_classes(ctx, {}, True)
    assert len(calls) > 2


def test_sparse_worker_direct_write_abandons_untracked_state(monkeypatch):
    graph = exports()
    _, _, plan = ti._build_worker_sparse_preload(graph)
    original = ti._preload_class_type_from_export
    calls = []

    def escaped_write(ctx, *args, **kwargs):
        calls.append(1)
        result = original(ctx, *args, **kwargs)
        ctx.class_types["diagnostic"] = ti._make_class_type("Probe", "", (), ())
        return result

    monkeypatch.setattr(ti, "_preload_class_type_from_export", escaped_write)
    for root in graph:
        calls.clear()
        delta = ti._sparse_preload_root_delta(graph, root, plan)
        if calls:
            assert delta is None
            break
    else:
        pytest.fail("fixture did not execute a dirty resolver action")


def test_sparse_worker_fallback_rebuilds_independent_dense_plan(monkeypatch, tmp_path):
    from pcc.frontends.python import preload_delta_worker as worker
    from pcc.frontends.python.pipeline_exports import _native_export_to_wire, _write_native_exports_wire

    graph = exports()
    _, _, by = ti._preload_index_plan(graph)
    expected = tuple((root, *ti.preload_root_delta(graph, root, by)) for root in graph)
    exports_path = tmp_path / "exports.json"
    roots_path = tmp_path / "roots.txt"
    out_path = tmp_path / "result.json"
    _write_native_exports_wire(str(exports_path), graph, {})
    roots_path.write_text("\n".join(graph) + "\n", encoding="utf-8")
    monkeypatch.setattr(ti, "_sparse_preload_root_delta", lambda *args: None)
    assert worker.run(str(exports_path), str(roots_path), str(out_path)) == 0
    assert out_path.read_text(encoding="utf-8") == json.dumps(_native_export_to_wire(expected))


# The private resolver mirrors a small, deliberately frozen set of ordinary
# source owners. Any semantic change (or an additional untracked point read)
# must force review and a renewed differential proof, not silently diverge.
_SPARSE_RESOLVER_SOURCE_OWNERS = {
    "_class_type_from_export": "be24fc9dfc56edb721dddd765c222c9f2dcb7463df9a7c5189d8ba3b8605640f",
    "_preload_unique_external_classes": "1a57aaae9d12e6657a95322b1bfd8e096fc45243d37eded017aed201c327cb02",
    "_resolve_export_type_refs": "94191b0c9b82e998fa210952f6011ac64bdec646ad01e41d3a420810cbcc28e0",
    "annotation_bound_module": "b0faa5bb878bc92bd5daca3cd4165d2dad4be1b1c74416a5056c18744f16afa8",
    "resolve_type_refs": "b71b826857450bd10dd2902be4c98629ffe04000ced2ee387a684cf715078207",
    "_resolve_preload_type_refs": "17cd51a59355a19b999c23d098951e5d98d3e4636b020bea77682f4b97607862",
    "_preload_resolve_base_export": "3e12581d68e6716620f53a3081951d48e323c129f0cdc7242c4264f26a5d9f2c",
    "_preload_class_type_from_export": "85cf0a51376ca4d90b37bce2afcf5d428b820116b3aa4df720376a00929f5793",
    "_preload_resolve_export_type_refs": "c2cd1176a9f5095e0a997e8eb0a9bb37c8a7157a7f4ed73c863df217c824a444",
    "_preload_external_get": "f6265da6e35c72bbafc268a325bedb595979d7e35221f45b9003f5af56142e88",
    "_preload_class_get": "507fc7958ab5b21a549c1247728fbd10a6782f5b54c17d151a0bd492995ed961",
    "_build_worker_sparse_preload": "f7db905fa89c1aebd2a21f9d81664e87f139477559b63dc2394f00c5d64a8cdd",
}


def _assert_source_owners(source, expected):
    import ast
    import hashlib

    actual = {}
    for node in ast.walk(ast.parse(source)):
        if isinstance(node, ast.FunctionDef) and node.name in expected:
            assert node.name not in actual
            segment = ast.get_source_segment(source, node)
            actual[node.name] = hashlib.sha256(segment.encode()).hexdigest()
    changed = [name for name in expected if actual.get(name) != expected[name]]
    assert not changed, "sparse preload resolver owner drift: " + ", ".join(changed)


def test_sparse_preload_private_mirror_requires_review_on_owner_drift():
    from pathlib import Path
    from pcc.frontends.python import pipeline_closed_world

    source = Path(ti.__file__).read_text(encoding="utf-8")
    _assert_source_owners(source, _SPARSE_RESOLVER_SOURCE_OWNERS)
    base_source = Path(pipeline_closed_world.__file__).read_text(encoding="utf-8")
    _assert_source_owners(base_source, {
        "resolve_class_base_export": "40a4560d32c97397c5617d4af20d88b264b7e9128f52199f6de297647d83f070",
    })
    # Model an unreviewed direct read in the private sparse resolver; the
    # ownership tripwire must reject it rather than accepting stale traces.
    old = "found = _preload_class_get(ctx, class_key, sparse_state)"
    assert source.count(old) == 1
    changed = source.replace(old, "found = ctx.class_types.get(class_key)")
    with pytest.raises(AssertionError, match="_preload_resolve_export_type_refs"):
        _assert_source_owners(changed, _SPARSE_RESOLVER_SOURCE_OWNERS)
