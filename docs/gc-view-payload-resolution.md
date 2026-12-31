# Actual native bytearray payload resolution

The final view scalar preparation needs the actual underlying
bytearray, not just a base that happens to be an instance. The
source translator now projects the real native/C-extension
classification calls, the class pointer check, the builtin payload
slot lookup and `py_bytearray_payload`. Source function bodies and
layout offsets are bound to the production source. The instance
storage-slot count projection is restricted to valid ordinary
nonnegative class geometry and reuses the existing physical-size
arithmetic and geometry-seal proof.

For an ordinary native instance (tag 11 or native user-class tag
104 through 65535), the actual managed-pointer read, instance
type tag, counted class slot, class header tag and actual class
field/size words establish the native classification. The
C-extension type count read is an explicit snapshot interface;
ordinary native tags are below its extension range regardless of
the count. The actual registry read is an explicit source premise,
not an invented claim that a raw pointer is still managed.

The proof computes the appended payload slot as
`24 + (fields + 1) * 8` from the same ordinary geometry used by
the GC visitor. The payload link and native bytearray tag are read
from actual memory. Classes without a reserved appended payload
and an existing but empty appended slot correctly return NULL.
A null or tagged receiver takes the no-header path. Native subclass
storage resolution is now the real source dispatch rather than an
arbitrary returned storage identity. Under these physical geometry,
managed-index and held-epoch premises, the actual scalar view
preparation call is equal to the previously proved scalar write
projection. General foreign/C object behavior, all managed registry
and final graph realization at the post-callback cut, and global GC
acceptance remain separate.

## Original Linux actual runtime verification

Parent `a49d77093f417de02ddef9184a239100220c8bcd`; runtime unchanged;
owned threaded archive SHA-256
`b7635c8656362601cf4f21a2a4ad2074d718cff5cb8cfcc815871719c14f254d`.

The new native fixture constructs four real bytearray subclass shapes
with 0, 1, 4 and 8 declared fields. It checks actual managed/native
classification, class tag, physical size, the exact returned slot
address and payload identity/tag, memoryview export count 1→0,
and an ordinary non-payload class of the same shape (NULL slot).
It additionally tests null, tagged and ordinary builtin value
rejection by the subclass-payload helper. Five process trials pass
all shapes, along with three class-layout-seal processes (40 native
reservation/instance races each) and five instance payload-stripe
processes. The three native tests completed in 35.89 seconds.

Final ELF SHA-256:
- payload identity: `74fad7accad6b75eda44ccd548d2565d3d88b3c3449d856b72f7cfcca7eaa65e`
- class layout: `517ff69b7f0fe81baef695bbe5bfd55736c12bcf459ce5dfcd9e4b23e7e1e373`
- payload stripe: `6ff691a57e1c24e7f4ce0cc95941db2f24375c304865cebec1412e14fd53c3c4`.

Seven source controls passed, including wrong slot extent/offset,
wrong managed predicate, native/extension type classification and
wrong payload type.

The project checker accepted 1,504 declarations in 52 modules; the
independent checker verified 1,629. Certificate SHA-256:
`91ab32792f8744a797e8b00d95479c5cf31708d1fd20cb1af016c2671b4b1327`.
The independent-certificate pytest case was not counted among the
seven source controls; the checker and recheck ran directly.

The [stable managed-provenance proof](gc-managed-provenance.md)
supplies the actual managed-read result from the exact registry
source-membership witness and verifies fast/complete query agreement.
Full registration/lifetime and final-heap realization remain explicit.
