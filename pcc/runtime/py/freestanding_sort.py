"""The C search and sort callbacks shared by all freestanding targets."""

from pcc import i64
from pcc.extern import c_abi_export, c_abi_typed_export, c_ptr
from pcc.unsafe import (
    call_c_abi, load_i32, load_i8, null, ptr_add, stack_alloc, store_i8,
)

__pcc_freestanding__ = True


@c_abi_export("pcc_c_compare_elements")
def _compare(comparison: c_ptr, left: c_ptr, right: c_ptr) -> i64:
    result = stack_alloc(4)
    call_c_abi(comparison, "i32", ("ptr", "ptr"), (left, right), result)
    return load_i32(result, 0)


@c_abi_export("pcc_c_swap_elements")
def _swap(left: c_ptr, right: c_ptr, size: i64) -> None:
    index: i64 = 0
    while index < size:
        byte: i64 = load_i8(left, index)
        store_i8(left, index, load_i8(right, index))
        store_i8(right, index, byte)
        index = index + 1


@c_abi_export("pcc_c_sift_down")
def _sift_down(base: c_ptr, root: i64, count: i64, size: i64, comparison: c_ptr) -> None:
    while root * 2 + 1 < count:
        child: i64 = root * 2 + 1
        if child + 1 < count and _compare(
            comparison, ptr_add(base, child * size), ptr_add(base, (child + 1) * size),
        ) < 0:
            child = child + 1
        if _compare(comparison, ptr_add(base, root * size), ptr_add(base, child * size)) >= 0:
            return
        _swap(ptr_add(base, root * size), ptr_add(base, child * size), size)
        root = child


@c_abi_typed_export("qsort", "void", ("ptr", "u64", "u64", "ptr"))
def qsort_c(base: c_ptr, count: i64, size: i64, comparison: c_ptr) -> None:
    # Heapsort: in place, and O(n log n) comparisons for every input order.
    root: i64 = count // 2 - 1
    while root >= 0:
        _sift_down(base, root, count, size, comparison)
        root = root - 1
    last: i64 = count - 1
    while last > 0:
        _swap(base, ptr_add(base, last * size), size)
        _sift_down(base, 0, last, size, comparison)
        last = last - 1


@c_abi_typed_export("bsearch", "ptr", ("ptr", "ptr", "u64", "u64", "ptr"))
def bsearch_c(key: c_ptr, base: c_ptr, count: i64, size: i64, comparison: c_ptr) -> c_ptr:
    first: i64 = 0
    while first < count:
        middle: i64 = first + (count - first) // 2
        element = ptr_add(base, middle * size)
        order: i64 = _compare(comparison, key, element)
        if order == 0:
            return element
        if order < 0:
            count = middle
        else:
            first = middle + 1
    return null()
