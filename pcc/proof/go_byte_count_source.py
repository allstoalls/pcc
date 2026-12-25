"""Projected Count owner/read states; generated, do not edit.

Premises: existing source-bound allocator creates registered initialized
full byte owners and serialized live backing. Static string backing is an
ordinary immutable descriptor. No proof of general slice lifetimes.
"""
from pcc.proof.go_byte_compare_source import Owners, Pair, borrowed_compare, registered_left, retired, roots
from pcc.proof.runtime import Bool, Nat, suc

# emit_count_loop 1771c767e6c0853e5acae245da7ea19a6aadb15a6ec98b2bc3b744043171d665
# emit_count_string_body ca32cd3406525f0d51919f90f5ac2dbb9d4a545dd2c0a81ce90cea36dbe3effa
# emit_locked_count e3e2aba297b7ffbcd0769261339176062365caad77a50afde2f38013304a4c56
# byte_count_group.lower 73e12899188f25b68cb2c85ec37d677b2c493ad0ce0de5115a3a70b5f51ca5a7
# byte_count_group.statement 902ff838b541f83fb0ca05680a93ceb369c206f87acedd4c017b47de91730459

def advance_count(total: Nat, matched: Bool) -> Nat:
    return suc(total) if matched else total

def begin_count(base: Nat, acquired: Bool) -> Owners:
    return registered_left(base, acquired)

def borrowed_count(base: Nat, acquired: Bool) -> Owners:
    return Pair(base, acquired, False)
