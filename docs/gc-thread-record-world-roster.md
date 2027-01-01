# Thread-record identities, world-stop authority and native roots

The production thread registry is linked under the world mutex. A
new thread waits until no world stop is active, increments the live
count, installs its TLS identity and links its record. Departure
unlinks the exact TLS record before decrementing the count; it
cannot run while parked or exited, while a no-park region is active,
or as the owner of a stopped world. The child of a fork keeps its
own record and resets the live count to one. The other stacks may
remain mapped with counted references; removing their records is
not a proof that their references can be freed.

The source-bound roster model tracks unique thread IDs, total record
count and membership in the world protocol's registered live set.
The join theorem adds the fresh ID, the part theorem removes only
that identity, and both preserve exact count, membership and
uniqueness. World steps which do not change the live set preserve
the roster. The child roster represents the sole survivor.

After the owner returns from the stop wait, the already-proved
world invariant rules out every other running thread, and the owner
cannot unregister while it owns the stop. New admission is also
barred. The record list therefore has no admitted mutation during
that same stopped epoch (fork transitions to a new process). The
formal bridge supplies exact live-thread membership alongside the
native `StackFrames` witness constructed from the actual observed
thread record chain.

The source projection checks the actual registration/departure
mutex sections, record-link/unlink bodies and existing world
protocol. The model still assumes the physical observed record
identities agree with the logical roster and that valid registered
threads own their TLS record; this is not a proof of arbitrary
foreign threads bypassing the runtime. Actual native regression on
Linux registers four peers, checks all five unique identities against
the live count inside stops nested once, then checks only the
remaining main thread after peer departure, for three rounds.
