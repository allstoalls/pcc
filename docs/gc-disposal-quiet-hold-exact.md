# Quiet disposal's pre-hold count equation

The actual flag/hold loop visits the selected array once and increments
each live member's header count. Given the unique candidate roster, the
proved `raised_once` relation says that a selected object receives
exactly one new counted hold, and every other object's count is
unchanged.

In a fresh view with no old collector holds, the exact observed
post-hold count equation can therefore be inverted to recover the
pre-hold count equation. `quiet_from_actual_raised_counts` supplies
this equation to the existing quiet-path direct disposal proof rather
than imposing it as an independent premise.

The inputs include the actual held count observation, the complete
Prepared snapshot and the corresponding current unmarked verdict.
Weak processing and other intervening phases must preserve that
observation. This is a no-callback branch theorem, not a claim that
arbitrary callback mutations preserve the old counts or that every
production witness has already been constructed. The source test
binds hold placement and count increment to the actual collector.
