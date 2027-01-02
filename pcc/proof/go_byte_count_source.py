"""Projected Count owner/read states; generated, do not edit.

Premises: existing source-bound allocator creates registered initialized
full byte owners and serialized live backing. Static string backing is an
ordinary immutable descriptor. No proof of general slice lifetimes.
"""
from pcc.proof.go_byte_compare_source import Owners, Pair, borrowed_compare, registered_left, retired, roots
from pcc.proof.runtime import Bool, Nat, suc

# checked_count_fallback 42413dd134fb2e03d2c8bce1a2d97edb5826ee2b32722679ba18b27fcc082a3b
# emit_original_count_fallback 96197d4f8d551b0f40549a12c92370f93e834d4b7d189eb8ba3cfc357def652e
# emit_count_loop 1771c767e6c0853e5acae245da7ea19a6aadb15a6ec98b2bc3b744043171d665
# emit_count_string_body ca32cd3406525f0d51919f90f5ac2dbb9d4a545dd2c0a81ce90cea36dbe3effa
# emit_locked_count eeecb37fde682f9f13267f272170863817314750f1bdf4a7121e201ea7ab3a2a
# Lowerer.managed_count_range_inputs 11eaae2767af3cb39e007af50bd8366a080c50fe8e60155169499a8cf5dd0211
# Lowerer.range 225ffc5d5f2c23a3a656646d49fb86af0b65d71c2a6d5a3fa6dd82b2228aa084
# Lowerer.span_element_address 3897b818a1a72fa571dc976a885dba91aa165ea88f208239f7f7397bd31af1ee
# byte_count_group.lower 73e12899188f25b68cb2c85ec37d677b2c493ad0ce0de5115a3a70b5f51ca5a7
# byte_count_group.statement 902ff838b541f83fb0ca05680a93ceb369c206f87acedd4c017b47de91730459
#
# What the ordinary lowerer emits for countGeneric:
# define internal i64 @__pcc_go_pkg_696e7465726e616c2f62797465616c67_636f756e7447656e65726963(ptr %.1, i8 %.2) {
# entry:
#   %array_temp_0.3 = alloca i64
#   %local_0.4 = alloca ptr
#   %local_1.5 = alloca i8
#   %local_2.6 = alloca i64
#   %local_3.7 = alloca i64
#   %local_4.8 = alloca i8
#   store ptr %.1, ptr %local_0.4
#   store i8 %.2, ptr %local_1.5
#   store i64 0, ptr %local_2.6
#   %.9 = load ptr, ptr %local_0.4
#   %.10 = call i64 (ptr) @pcc_rt_managed_element_count(ptr %.9)
#   %.11 = icmp ne i64 %.10, 0
#   br i1 %.11, label %count_fallback_data, label %count_fallback_range_ready
#
# count_fallback_data:
#   %.12 = call ptr (ptr) @pcc_rt_managed_data(ptr %.9)
#   br label %count_fallback_range_ready
#
# count_fallback_range_ready:
#   %.13 = phi ptr [null, %entry], [%.12, %count_fallback_data]
#   store i64 0, ptr %array_temp_0.3
#   br label %range_check
#
# range_check:
#   %.14 = load i64, ptr %array_temp_0.3
#   %.15 = icmp ult i64 %.14, %.10
#   br i1 %.15, label %range_body, label %range_done
#
# range_body:
#   %.16 = getelementptr i8, ptr %.13, i64 %.14
#   %.17 = load i8, ptr %.16
#   store i8 %.17, ptr %local_4.8
#   %.18 = load i8, ptr %local_4.8
#   %.19 = load i8, ptr %local_1.5
#   %.20 = icmp eq i8 %.18, %.19
#   br i1 %.20, label %if_yes, label %if_no
#
# range_post:
#   %.23 = add i64 %.14, 1
#   store i64 %.23, ptr %array_temp_0.3
#   br label %range_check
#
# range_done:
#   %.24 = load i64, ptr %local_2.6
#   ret i64 %.24
#
# if_yes:
#   %.21 = load i64, ptr %local_2.6
#   %.22 = add i64 %.21, 1
#   store i64 %.22, ptr %local_2.6
#   br label %if_done
#
# if_no:
#   br label %if_done
#
# if_done:
#   br label %range_post
# }

def advance_count(total: Nat, matched: Bool) -> Nat:
    return suc(total) if matched else total

def begin_count(base: Nat, acquired: Bool) -> Owners:
    return registered_left(base, acquired)

def borrowed_count(base: Nat, acquired: Bool) -> Owners:
    return Pair(base, acquired, False)
