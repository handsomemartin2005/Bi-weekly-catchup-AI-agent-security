"""Content identity of the installed, closed implementation (not a version label)."""
from functools import lru_cache
from hashlib import sha256
from pathlib import Path


@lru_cache(maxsize=1)
def implementation_hash():
    root=Path(__file__).resolve().parents[1]
    digest=sha256()
    for path in sorted(root.rglob('*.py')):
        digest.update(path.relative_to(root).as_posix().encode()+b'\0')
        digest.update(path.read_bytes()+b'\0')
    return digest.hexdigest()
