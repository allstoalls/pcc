"""Generate only fresh checked-hash bytecode from authenticated Stage1 sources.

Invoked by the selected host interpreter with a private empty pycache prefix.
This is explicit compilation, not import-time writes or a reused cache.
"""
from __future__ import annotations

import hashlib
import importlib.util
import json
from pathlib import Path
import py_compile
import struct
import sys


def main():
    root, inventory_path, prefix = map(Path, sys.argv[1:])
    root = root.resolve(strict=True)
    prefix = prefix.resolve(strict=True)
    if Path(sys.pycache_prefix).resolve() != prefix or not sys.dont_write_bytecode or any(prefix.iterdir()):
        raise RuntimeError("checked cache requires the private fresh prefix and no import-time writes")
    inventory = json.loads(inventory_path.read_text())
    files = []
    for row in inventory:
        relative = Path(row['path'])
        if relative.suffix != '.py' or relative.parts[0] not in ('pcc','scripts') or row['kind'] != 'file':
            continue
        source = root / relative
        if source.is_symlink() or not source.is_relative_to(root):
            raise RuntimeError("invalid checked-cache source path")
        data = source.read_bytes()
        if len(data) != row['size'] or hashlib.sha256(data).hexdigest() != row['sha256']:
            raise RuntimeError("checked-cache source differs from authenticated inventory")
        cache = Path(importlib.util.cache_from_source(str(source)))
        if not cache.is_relative_to(prefix) or cache.exists():
            raise RuntimeError("checked-cache destination is not private and fresh")
        py_compile.compile(str(source), cfile=str(cache), doraise=True,
                           invalidation_mode=py_compile.PycInvalidationMode.CHECKED_HASH)
        payload = cache.read_bytes()
        source_hash = importlib.util.source_hash(data)
        if (len(payload) < 16 or payload[:4] != importlib.util.MAGIC_NUMBER
                or struct.unpack('<I',payload[4:8])[0] != 3 or payload[8:16] != source_hash):
            raise RuntimeError("checked-cache header/source hash differs")
        files.append(dict(path=str(cache.relative_to(prefix)), source=row['path'],
                          source_sha256=row['sha256'], source_hash=source_hash.hex(),
                          size=len(payload), sha256=hashlib.sha256(payload).hexdigest()))
    print(json.dumps({'schema':'pcc.stage1.checked-bytecode.v1','files':files},separators=(',',':'),sort_keys=True))


if __name__ == '__main__':
    main()
