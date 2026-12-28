"""Read original Scala units, checking their bytes against Spark's release lock."""
from functools import lru_cache
from pathlib import Path

from scripts.pinned_releases import blob_id, digest, indexed_blobs, load_lock


SPARK = Path(__file__).resolve().parents[2] / "projects" / "spark-4.3.0"
CORE = "core/src/main/scala/org/apache/spark/"
UTILS = "common/utils/src/main/scala/org/apache/spark/"
PARTITION = CORE + "Partition.scala"


@lru_cache(maxsize=1)
def pinned_blobs():
    blobs = indexed_blobs(SPARK.name)
    assert digest(blobs) == load_lock(SPARK.name)["digest"]
    return blobs


def read_spark(name):
    data = (SPARK / name).read_bytes()
    assert blob_id(data) == pinned_blobs()[name]
    return data.decode("utf-8")
