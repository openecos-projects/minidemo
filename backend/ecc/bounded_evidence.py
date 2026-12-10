"""Snapshot large Linux artifacts with bounded writeback and cache advice.

Use for completed, immutable stage outputs. This retains the snapshot format
used by summarize_results.ref without modifying already frozen flow scripts.
It syncs only its own temporary output and advises only processed clean ranges;
it neither clears host caches nor changes source artifacts or native limits.
"""
import hashlib
import os
from pathlib import Path
import tempfile


def bounded_ref(path, *, root, chunk_bytes=1024**2, flush_bytes=4*1024**2):
    if chunk_bytes <= 0 or flush_bytes < chunk_bytes:
        raise ValueError('Require positive chunks and flush_bytes >= chunk_bytes')
    root, path = Path(root), Path(path)
    observed = str(path.relative_to(root))
    evidence = root/'build/ecc/evidence'
    evidence.mkdir(parents=True, exist_ok=True)
    temporary = None

    def drop(stream, start, length):
        if length:
            os.posix_fadvise(stream.fileno(), start, length, os.POSIX_FADV_DONTNEED)

    def chunks(stream):
        stream.seek(0)
        while True:
            start = stream.tell()
            data = stream.read(chunk_bytes)
            if not data:
                break
            drop(stream, start, len(data))
            yield data

    def same(left, right, expected):
        digest = hashlib.sha256()
        right.seek(0)
        for data in chunks(left):
            digest.update(data)
            start = right.tell()
            actual = right.read(len(data))
            drop(right, start, len(actual))
            if actual != data:
                raise ValueError('Evidence content mismatch or changing source')
        if right.read(1) or digest.hexdigest() != expected:
            raise ValueError('Evidence size/hash mismatch or changing source')

    try:
        # Retain this descriptor across passes, including atomic replacement
        # of the original pathname by an unrelated producer.
        with path.open('rb') as source:
            digest = hashlib.sha256()
            for data in chunks(source):
                digest.update(data)
            hexdigest = digest.hexdigest()
            frozen = evidence/hexdigest/path.name
            result = {'path': str(frozen.relative_to(root)), 'sha256': hexdigest,
                      'observed_path': observed}
            if frozen.exists():
                with frozen.open('rb') as previous:
                    same(source, previous, hexdigest)
                return result

            copied = hashlib.sha256()
            with tempfile.NamedTemporaryFile(dir=evidence, prefix='.bounded-snapshot-',
                                             delete=False) as target:
                temporary = Path(target.name)
                synced = 0

                def sync():
                    nonlocal synced
                    target.flush()
                    os.fdatasync(target.fileno())
                    end = target.tell()
                    drop(target, synced, end-synced)
                    synced = end

                for data in chunks(source):
                    copied.update(data)
                    # Sync before a chunk could exceed the dirty-byte budget.
                    if target.tell()-synced+len(data) > flush_bytes:
                        sync()
                    target.write(data)
                sync()
            if copied.hexdigest() != hexdigest:
                raise ValueError('Source changed while copying evidence')
            frozen.parent.mkdir(parents=True, exist_ok=True)
            try:
                os.link(temporary, frozen)
            except FileExistsError:
                with temporary.open('rb') as snapshot, frozen.open('rb') as previous:
                    same(snapshot, previous, hexdigest)
            return result
    finally:
        if temporary is not None:
            temporary.unlink(missing_ok=True)
