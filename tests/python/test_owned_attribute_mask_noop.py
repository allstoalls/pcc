"""Private value-only import mask leaves public identity and hooks intact."""
import pytest

from pcc.frontends.python import pipeline_dependency_closure as closure
from pcc.frontends.python import pipeline_import_scan as scan


def _fresh_source():
    return "".join(["import alpha\n", "from beta import value\n"])


def test_owned_marker_absent_skips_only_private_copy():
    source = _fresh_source()
    public = scan._without_attribute_error_handler_imports(source)
    assert public == source and public is not source
    assert scan.release_owned_coordinator_lexical_caches()
    try:
        expected = scan._without_inactive_runtime_imports(public)
        assert scan.release_owned_coordinator_lexical_caches()
        result = closure._without_attribute_and_inactive_runtime_imports(source)
        assert result == expected
        # Fresh owned runtime cache sees the original value object only on
        # the private composition. Public identity remains unchanged.
        assert any(key is source for key in scan._WITHOUT_TYPE_CHECKING_CACHE)
        assert scan._without_attribute_error_handler_imports(source) is not source
        assert closure._without_attribute_and_inactive_runtime_imports(source) is result
    finally:
        scan.release_owned_coordinator_lexical_caches()


@pytest.mark.parametrize("source", [
    "import sys\nif sys.implementation.name != 'pcc':\n    import hidden\nimport keep\n",
    "try:\n    modern()\nexcept AttributeError:\n    import legacy\nimport keep\n",
    "from typing import TYPE_CHECKING as CHECK\nif CHECK:\n    import hidden\nimport keep\n",
    "import first\r\nfrom second import value\vimport third\x85",
    "",
    "import single",
])
def test_private_composition_value_matches_public_pipeline(source):
    assert scan.release_owned_coordinator_lexical_caches()
    try:
        expected = scan._without_inactive_runtime_imports(
            scan._without_attribute_error_handler_imports(source)
        )
        assert scan.release_owned_coordinator_lexical_caches()
        assert closure._without_attribute_and_inactive_runtime_imports(source) == expected
    finally:
        scan.release_owned_coordinator_lexical_caches()


@pytest.mark.parametrize("hook", ["attribute", "runtime", "discovery", "cache"])
def test_private_mask_custom_observers_keep_old_copy_and_order(monkeypatch, hook):
    source = _fresh_source()
    seen = []
    assert scan.release_owned_coordinator_lexical_caches()
    try:
        if hook == "attribute":
            original = closure._without_attribute_error_handler_imports
            def observe(value):
                seen.append(("attribute", value is source))
                return original(value)
            monkeypatch.setattr(closure, "_without_attribute_error_handler_imports", observe)
        elif hook == "runtime":
            original = closure._without_inactive_runtime_imports
            def observe(value):
                seen.append(("runtime", value is source))
                return original(value)
            monkeypatch.setattr(closure, "_without_inactive_runtime_imports", observe)
        elif hook == "discovery":
            original = scan._source_import_discovery_text
            def observe(value):
                seen.append(("discovery", value is source))
                return original(value)
            monkeypatch.setattr(scan, "_source_import_discovery_text", observe)
        else:
            class Cache(dict):
                def get(self, key, default=None):
                    seen.append(("cache", key is source))
                    return super().get(key, default)
            monkeypatch.setattr(scan, "_WITHOUT_TYPE_CHECKING_CACHE", Cache())

        assert closure._without_attribute_and_inactive_runtime_imports(source) == source
        assert seen == [(hook, hook == "attribute")]
    finally:
        monkeypatch.undo()
        scan.release_owned_coordinator_lexical_caches()


def test_custom_string_retains_original_splitlines_callback():
    calls = []
    class Source(str):
        def splitlines(self, keepends=False):
            calls.append(keepends)
            return super().splitlines(keepends)

    source = Source("import alpha\nfrom beta import value\n")
    assert scan.release_owned_coordinator_lexical_caches()
    try:
        assert closure._without_attribute_and_inactive_runtime_imports(source) == source
        assert calls == [True]
    finally:
        scan.release_owned_coordinator_lexical_caches()


def test_owned_actual_top_and_package_paths_use_private_composition(monkeypatch, tmp_path):
    calls = []
    original = closure._without_attribute_and_inactive_runtime_imports
    def observe(source):
        calls.append(source)
        return original(source)
    monkeypatch.setattr(closure, "_without_attribute_and_inactive_runtime_imports", observe)
    monkeypatch.setattr(closure, "_resolve_module_src_for_import", lambda root, name: None)
    monkeypatch.setattr(closure, "_locate_pcc_owned_component_source", lambda name: None)
    source = "import alpha\nfrom beta import value\n"
    closure._top_level_import_targets(str(tmp_path), source, top_level_only=True)
    pkg = tmp_path / "pkg"
    pkg.mkdir()
    entry = pkg / "entry.py"
    entry.write_text(source)
    closure._package_import_targets(str(entry), "pkg.entry", root_dir=str(tmp_path))
    assert calls == [source, source]
