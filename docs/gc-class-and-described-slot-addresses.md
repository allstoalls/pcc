# Source-specific class and described-layout address uniqueness

The class scanner reports base references as role two and derived
MRO, method and finalizer-cache data as borrowed role three. Only
attrs and metaclass at owner offsets 104 and 112 are role-one
owned words. Their actual source ordinal ranges and distinct
addresses give the unique clearable class footprint.

For version-one described layouts, the actual validator checks
ordered fixed and repeated reference offset tables, alignment,
fixed-prefix extent, repeated-element stride and total extent.
The existing admitted-geometry separation theorem proves different
ordinals have nonoverlapping eight-byte addresses. Connecting it
to the real ordinal trace supplies AddressesOnce from accepted
descriptor geometry itself, for every admitted fixed or repeated
layout. It is not a separate assumption that the descriptor's
reference offsets happen to be unique.

The source projections are checked. The original Linux current
source-equivalent class native traversal and described allocation/
retirement lifecycle tests pass. The trusted compiler-owned lifetime,
immutable descriptor and stable storage contracts remain explicit;
neither proof makes a foreign mutable pointer into a valid
descriptor or establishes all other runtime object families.
