# Partial pinned Java annotation metadata inputs

The source lock `annotation_metadata_inputs.json` identifies a **partial test
input fixture**, not a complete OpenJDK, JUnit, API Guardian or Commons Numbers
dependency closure. It is not part of the PCC runtime and provides no JUnit
engine, Assertions implementation, reflection, discovery or execution claim.

The fixture, when explicitly provisioned after source-distribution review, has
the 18 exact original payload paths in the lock under
`projects/java-annotation-metadata-pinned/`. This provenance document and lock
are intentionally outside that directory: admission requires the complete exact
payload set and rejects extra files. Source validation can use an independently
materialized exact packet via `PCC_JAVA_ANNOTATION_PACKET`; no fetch is performed
by the loader. An absent packet leaves the original metadata prerequisite
unrun; an explicit invalid packet fails closed. The existing independent
`PCC_JAVA_RAW_REFERENCE` JDK gate remains necessary for reference tests.

The lock records repository, commit, relative path, SHA-256, Git blob, byte
length and role for every entry. All original 16 prior source/license entries
are retained without changes; two original notice files are required in addition.
There are eight standard declaration sources, three independent annotation
declaration sources, one source inventory file, four license/exception files,
and two notice files: 18 files, 275,193 bytes. Only the eleven declaration
sources are passed to the annotation metadata frontend.

| Upstream pinned source | Original source/license/notice paths |
| --- | --- |
| [OpenJDK 8u](https://github.com/openjdk/jdk8u/tree/b661ee6ff840d6922aa7424a4d8f24760b21cf26) | Nine Java source files under `jdk8u/jdk/src/share/classes/java/lang/` (one inventory-only), original `jdk8u/LICENSE`, `jdk8u/ASSEMBLY_EXCEPTION`, `jdk8u/THIRD_PARTY_README`. The source headers state GPLv2 with Classpath exception. |
| [JUnit](https://github.com/junit-team/junit-framework/tree/659137a9dfeeea7c44abd87039710190abbfd02b) | Genuine `Test.java` and `Testable.java`, original `junit/LICENSE.md` and `junit/LICENSE-notice.md`. The source headers state EPL-2.0. |
| [API Guardian](https://github.com/apiguardian-team/apiguardian/tree/aa952a1b9d5b4e9cc0af853e2c140c2455b397be) | Genuine `API.java` and original `apiguardian/LICENSE`. The source header states Apache-2.0. |

Preserve upstream bytes, license and copyright statements, line endings and
notices without translating or normalizing. The pinned upstream root and relevant
selected module source tree metadata show the above notice inventory; this is
not a general license-compliance certification for whole upstream distributions.
No full upstream release is represented or registered by this partial fixture.

Original upstream Commons Numbers Primes test execution still requires genuine
JUnit Assertions, OpenTest4J, a complete library/build/reference dependency
closure and test execution. Metadata and original method symbol admission are
not project acceptance. Do not add replacement Assertions or a synthetic test
runner, or treat the original strict project gate as passed.
