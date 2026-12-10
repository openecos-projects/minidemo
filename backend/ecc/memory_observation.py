"""Read required memory accounting without requiring optional controllers.

Unavailable CPU/IO statistics must not discard valid memory measurements.
Missing or malformed required memory files still invalidate the sample; the
caller must report the error instead of substituting zero or inferring exit.
"""
from pathlib import Path


REQUIRED_FILES = (
    'memory.current', 'memory.high', 'memory.max', 'memory.swap.current',
    'memory.swap.max', 'memory.events', 'memory.pressure',
)
OPTIONAL_FILES = ('cpu.stat', 'io.stat')


def _text(path):
    with path.open('rb') as stream:
        raw = stream.read(65537)
    if len(raw) > 65536:
        raise ValueError('Oversized accounting file: ' + path.name)
    return raw.decode('ascii').strip()


def read_memory_cgroup(path):
    path = Path(path)
    result = {name: _text(path / name) for name in REQUIRED_FILES}
    for name in ['memory.current', 'memory.high', 'memory.max',
                 'memory.swap.current', 'memory.swap.max']:
        if result[name] == 'max' and name in ['memory.high', 'memory.max', 'memory.swap.max']:
            continue
        if int(result[name]) < 0:
            raise ValueError('Negative accounting value: ' + name)
    stats = {}
    for line in _text(path / 'memory.stat').splitlines():
        key, value = line.split()
        if key in stats:
            raise ValueError('Duplicate memory.stat key: ' + key)
        stats[key] = int(value)
    if not {'anon', 'file'} <= stats.keys():
        raise ValueError('memory.stat lacks anon or file accounting')
    result['memory.stat'] = stats
    for name in OPTIONAL_FILES:
        try:
            result[name] = _text(path / name)
        except (OSError, ValueError) as error:
            result.setdefault('optional_unavailable', {})[name] = {
                'error': type(error).__name__, 'errno': getattr(error, 'errno', None),
            }
    return result
