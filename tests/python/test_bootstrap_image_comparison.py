"""Exact compiler image identity and the diagnosis of a difference."""

from __future__ import annotations

import pytest

from scripts.bootstrap import PAGE_BYTES, compare_bytes, compare_files


def test_identical_images_have_no_difference():
    comparison = compare_bytes(b"\x7fELF same", b"\x7fELF same")
    assert comparison.identical and comparison.drift == "none"
    assert comparison.first_difference is None and comparison.differing_pages == 0
    assert comparison.describe() == "identical (9 bytes)"


def test_same_size_drift_names_its_first_offset_and_pages():
    left = bytearray(PAGE_BYTES * 4)
    right = bytearray(left)
    right[PAGE_BYTES + 7] = 1
    right[PAGE_BYTES * 3] = 2
    comparison = compare_bytes(bytes(left), bytes(right))
    assert not comparison.identical and comparison.drift == "bytes"
    assert comparison.first_difference == PAGE_BYTES + 7
    assert (comparison.differing_pages, comparison.total_pages) == (2, 4)
    assert comparison.describe() == (
        "bytes drift: sizes 16384 and 16384, first difference at offset 0x1007, 2 of 4 pages differ"
    )


def test_a_longer_image_differs_where_the_shorter_one_ends():
    left = b"a" * (PAGE_BYTES + 10)
    right = left + b"b" * (PAGE_BYTES * 2)
    comparison = compare_bytes(left, right)
    assert comparison.drift == "size"
    assert comparison.first_difference == len(left)
    assert (comparison.differing_pages, comparison.total_pages) == (3, 4)
    assert compare_bytes(right, left).first_difference == len(left)


def test_a_difference_at_a_page_boundary_counts_one_page():
    left = bytes(PAGE_BYTES * 2)
    right = bytes(PAGE_BYTES) + b"\x01" + bytes(PAGE_BYTES - 1)
    comparison = compare_bytes(left, right)
    assert comparison.first_difference == PAGE_BYTES
    assert comparison.differing_pages == 1
    assert compare_bytes(b"", b"").identical
    assert compare_bytes(b"", b"x").first_difference == 0


@pytest.mark.parametrize("chunk_pages", [1, 2, 256])
def test_file_comparison_reads_in_chunks_and_matches_the_byte_comparison(tmp_path, chunk_pages):
    left = bytes(range(256)) * (PAGE_BYTES // 256) * 5 + b"tail"
    edits = bytearray(left)
    edits[PAGE_BYTES * 2 + 3] ^= 1
    edits[PAGE_BYTES * 4] ^= 1
    cases = [left, bytes(edits), left[:PAGE_BYTES * 3 + 1], left + b"longer" * PAGE_BYTES]
    first = tmp_path / "pcc1"
    second = tmp_path / "pcc2"
    first.write_bytes(left)
    for right in cases:
        second.write_bytes(right)
        assert compare_files(first, second, PAGE_BYTES * chunk_pages) == compare_bytes(left, right)


def test_file_comparison_reads_whole_pages(tmp_path):
    image = tmp_path / "pcc1"
    image.write_bytes(b"compiler")
    with pytest.raises(ValueError, match="whole pages"):
        compare_files(image, image, PAGE_BYTES + 1)
    assert compare_files(image, image).receipt()["identical"] is True
