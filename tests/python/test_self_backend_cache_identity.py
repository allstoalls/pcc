from pcc.backend.self_backend_cache_identity import (
    MACHO_LINK_SOURCE_PATHS,
    self_backend_emitter_source_identity,
)


def test_instruction_encoder_participates_in_object_and_link_identities(tmp_path):
    relative = "pcc/backend/arm64_instruction.py"
    assert relative in MACHO_LINK_SOURCE_PATHS
    source = tmp_path / relative
    source.parent.mkdir(parents=True)
    source.write_text("WORD = 1\n", encoding="utf-8")
    before = self_backend_emitter_source_identity(tmp_path)
    source.write_text("WORD = 2\n", encoding="utf-8")
    assert self_backend_emitter_source_identity(tmp_path) != before


def test_emitter_identity_tracks_only_self_backend_implementation(tmp_path):
    backend_dir = tmp_path / "pcc" / "backend"
    backend_dir.mkdir(parents=True)
    emitter = backend_dir / "self_backend_emit.py"
    emitter.write_text("EMITTER = 1\n", encoding="utf-8")
    identity_helper = backend_dir / "self_backend_cache_identity.py"
    identity_helper.write_text("HELPER = 1\n", encoding="utf-8")
    unrelated = backend_dir / "package_backend.py"
    unrelated.write_text("PACKAGE = 1\n", encoding="utf-8")
    object_emitter = backend_dir / "owned_object_emit.py"
    object_emitter.write_text("OBJECT = 1\n", encoding="utf-8")

    first = self_backend_emitter_source_identity(tmp_path)
    unrelated.write_text("PACKAGE = 2\n", encoding="utf-8")
    identity_helper.write_text("HELPER = 2\n", encoding="utf-8")
    unrelated_change = self_backend_emitter_source_identity(tmp_path)
    emitter.write_text("EMITTER = 2\n", encoding="utf-8")
    emitter_change = self_backend_emitter_source_identity(tmp_path)
    object_emitter.write_text("OBJECT = 2\n", encoding="utf-8")
    object_change = self_backend_emitter_source_identity(tmp_path)
    # The direct producer is outside the self_backend*.py family glob.
    producer = backend_dir / "arm64_encode_producer.py"
    producer.write_text("ENCODER = 1\n", encoding="utf-8")
    producer_added = self_backend_emitter_source_identity(tmp_path)
    producer.write_text("ENCODER = 2\n", encoding="utf-8")
    producer_changed = self_backend_emitter_source_identity(tmp_path)
    fp_immediates = backend_dir / "aarch64_fp_immediates.py"
    fp_immediates.write_text("FP_IMMEDIATES = 1\n", encoding="utf-8")
    fp_immediates_added = self_backend_emitter_source_identity(tmp_path)
    fp_immediates.write_text("FP_IMMEDIATES = 2\n", encoding="utf-8")
    fp_immediates_changed = self_backend_emitter_source_identity(tmp_path)
    semantics = backend_dir / "self_backend_aarch64_semantics.py"
    semantics.write_text("SEMANTICS = 1\n", encoding="utf-8")
    semantics_added = self_backend_emitter_source_identity(tmp_path)
    semantics.write_text("SEMANTICS = 2\n", encoding="utf-8")
    semantics_changed = self_backend_emitter_source_identity(tmp_path)

    assert unrelated_change == first
    assert emitter_change != first
    assert object_change != emitter_change
    assert producer_added != object_change
    assert producer_changed != producer_added
    assert fp_immediates_added != producer_changed
    assert fp_immediates_changed != fp_immediates_added
    assert semantics_added != fp_immediates_changed
    assert semantics_changed != semantics_added
