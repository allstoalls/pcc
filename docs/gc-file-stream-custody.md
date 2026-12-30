# Native FILE stream custody at layer publication, detach and close

A lazy lower layer formerly copied the parent's raw stream and closed state
before the second graph-locked publication check. That check inspected only
the lower slot. In the actual source host model over a real descriptor, a
parent close between allocation and publication closed the descriptor once
and wrote `kept`, but published a lower wrapper still marked open and naming
the retired stream. The test never dereferenced that old stream.

A provisional lower wrapper is now closed and names no stream. Only a
winning publication, under the graph lease, reads the CURRENT parent stream
and closed status and attaches the owning edge. A losing wrapper has no
close right, and a standard provisional layer becomes immortal only on
publication. Native close commits its own closed state, takes a counted
lower reference for delegation, and surrenders its raw stream word in that
same lease; recursive close and actual I/O occur after release. Detach flushes
outside the lease, then revalidates the exact lower owner and native open
chain (including a raw-layer close that won meanwhile) before handing the
owning reference away. A failed detach cannot transfer a retired stream.

The existing sequential FILE retirement theorem remains applicable to the
successfully promoted chain. The new source-bound local custody algebra
proves that every sequence of publication, upper/lower claim, delegation,
detach and actual close preserves outstanding close rights plus completed
closes. Thus a native stream starts with one logical close right and can
never complete two closes in that model; a standard stream has no fclose
right. The proof assumes valid native layer identity/caller ownership and
actual graph-lock admission. This is not a guarantee for arbitrary
concurrent I/O, decoder/metadata mutation, linked-library recode replacement,
or all FILE object graph reachability. These resource borrower and foreign
publisher boundaries still need a separate synchronization argument.

## Verification

Using original Linux x86-64, exact runtime/compiler source parent
`697e7412272cbe23986d77cd540eeda7114778b3`, PCC-owned compiler, threads and
atomic counts. The host real-descriptor model validates close-before-publish,
close-vs-detach, lower close-vs-detach, loser publication and all prior
finalization orders; verifies close counts and buffered bytes. The native
program uses two real threads racing BufferedWriter.raw publication against
close without concurrent file I/O (the buffered bytes are written before
thread entry). Three runs of 30 races passed, every published raw wrapper was
closed, descriptors were closed and each file contained `kept`. Detach winner
kept its lower file usable (`kept on`); close winner refused detachment.
Existing native cyclic-file finalization also passed. No pcc1 claim.

- Combined old sequential retirement + new custody induction + graph lease:
  628 kernel declarations; 631 independent rechecks.
- 63 related host/source proof regression tests passed.
- Native source: `91c22efb4312f0798d0a60bd4ac6586c9e53ec6e198fff93baa0badc786977f9`
- Native executable: `636607e59311e810a66bcc950b9cf39ad53c3b795ee19ff0eff3cf3d7bcc4d6b`
- Parent archive: `b3fc7ce23a2307c061f009c7ce61b2c13c841a4d0dbed7a46150036a54ad0e4c`
- Candidate archive: `17f3c6106f5967d8d1b55f0989d180be138a0897c9800cc136f962728e4ecc19`

The integration parent `edd929429b9b57f0157531a617cd4e3267d76144` updates the
Python frontend. Its changed compiler identity is
`6139b0facba11e1fb2870730acbfbc8b7eeb7de8062fdc46590812d3abbb960f`.
The runtime archive was rebuilt with that exact compiler and is byte-identical
to the candidate above; its receipt records the new compiler digest. Both
native regression nodes were rerun and passed, including another 90
publication/close iterations. The integrated native executable SHA-256 is
`36c936046987b223471d70ff4ee984715c842c9e822ceda28b795d9610ccf145`.
The fixed FILE owner-slot and stopped-scan source projections were also
rebound to these source bodies without changing their projected maps;
56 related proof tests passed.
