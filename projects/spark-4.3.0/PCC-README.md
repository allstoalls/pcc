# Apache Spark 4.3.0: locked Java and Scala source frontier

**Target:** build Spark from its own source with pcc alone, run it natively and
pass its own tests. As with NumPy, no JVM, `javac`, `scalac`, Maven or prebuilt
JAR takes part. An external JDK or Scala compiler may only serve as a reference.

The fixture is official **Spark 4.3.0**, pinned to
[98bc0212c94705434471627068f41e374ccab143](https://github.com/apache/spark/tree/98bc0212c94705434471627068f41e374ccab143)
(tag `v4.3.0`, committed 2026-10-27, Apache-2.0). Its `pom.xml` selects Java 17
and Scala 2.13.18.

## What Spark needs from pcc

Outside `examples/` and `project/` the release holds:

| Language | Production files | Size | Test files | Size |
| --- | ---: | ---: | ---: | ---: |
| Scala | 3,307 | 32.6 MiB | 2,823 | 38.7 MiB |
| Java | 860 | 3.9 MiB | 351 | 2.4 MiB |

Spark is therefore first of all a Scala program. Passing it needs a Scala 2.13
frontend and the Scala standard library compiled from source. It does not cover
Scala 3 or the Scala 2.13 features that Spark and its dependencies never use.

Spark also depends on these parts of the JVM, which the pinned roots show:

- `CodeGenerator.scala` writes Java source while a query runs, compiles it with
  Janino or the JDK compiler and loads the classes. Native Spark needs pcc's
  Java frontend inside the running program.
- `ClosureCleaner.scala` reads the bytecode of closures. Native closures need
  the same information from the compiler.
- `Platform.java` uses `sun.misc.Unsafe`.

## Selection

`pcc-source-lock.json` pins 24 complete original files (592,753 bytes) with
their Git blob IDs, SHA-256, sizes and immutable URLs. Every blob ID was
compared with the release commit's tree.

- `common/sketch`, the whole module: 11 production Java files, one Java and
  three Scala test files, and its `pom.xml`. The production code imports only
  `java.*` and `sun.misc.Unsafe`.
- Five Scala roots: `Partition.scala` (a small trait), `SparkContext.scala`,
  `SparkSubmit.scala` (the program entry), `ClosureCleaner.scala` and
  `CodeGenerator.scala`.
- Root `LICENSE`, `NOTICE` and `pom.xml`.

The other modules, the Maven dependencies, JUnit and ScalaTest are not pinned.
No build, upstream test or Spark program has run with pcc.

## Current frontier

`tests/java/test_source_spark_project.py` records the first blocker of every
Java production file and checks that the CLI names Scala as missing.

```sh
uv run pytest -x -q tests/java/test_source_spark_project.py
```

The [roadmap](../../docs/multilanguage-roadmap.md#scala-and-apache-spark) gives
the order of work.
