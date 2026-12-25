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
# Lowerer.lower 6c5a24c54732fe9de651fc3b92b8d02e2c366be5f4a4875bae870e59145475d0
# Lowerer.span_element_address 3897b818a1a72fa571dc976a885dba91aa165ea88f208239f7f7397bd31af1ee
# Analyzer.__init__ a8708f3ff5828d7cf8a51c04998a7ad9c157feaa324eea1cc0dcc8e2f85d1b36
# Analyzer.analyze 9c1faea7afc80f7646cf30d69e907b8e0624568d8c31dcb08625dbfab6177d8e
# Analyzer.analyze_function ee8e53cffd5dd1dc06d2d540b13d4375b4bae9388b1c57e1ad0be4f4b52174fb
# Analyzer.statement 010d1590d760aab74c0fe9047bfdf160606ac698daa74c807924bb80c4cbb6b4
# byte_count_group.lower 73e12899188f25b68cb2c85ec37d677b2c493ad0ce0de5115a3a70b5f51ca5a7
# byte_count_group.statement 902ff838b541f83fb0ca05680a93ceb369c206f87acedd4c017b47de91730459

def advance_count(total: Nat, matched: Bool) -> Nat:
    return suc(total) if matched else total

def begin_count(base: Nat, acquired: Bool) -> Owners:
    return registered_left(base, acquired)

def borrowed_count(base: Nat, acquired: Bool) -> Owners:
    return Pair(base, acquired, False)
