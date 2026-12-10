"""Bound native STA worker threads independently of corner concurrency.

ECC 20261208's native JSON parser reads STA.-thread_number. Its default
128 threads overrides OMP_NUM_THREADS. Only use on a new, inactive workspace;
the caller owns freezing inputs and recording the configuration difference.
"""
from copy import deepcopy
import re


def configure(config, threads):
    if isinstance(threads, bool) or not isinstance(threads, int) or not 1 <= threads <= 16:
        raise ValueError('Native STA thread budget must be an integer from 1 to 16')
    if config.get('max_parallel_corners') != 1:
        raise ValueError('This bounded recovery requires serial STA corners')
    if 'STA' in config and not isinstance(config['STA'], dict):
        raise ValueError('STA settings must be a mapping')
    result = deepcopy(config)
    result.setdefault('STA', {})['-thread_number'] = str(threads)
    return result


def observed_threads(path):
    """Read explicit native configuration reports, ignoring unrelated numbers."""
    result, pending = [], False
    with path.open(errors='replace') as stream:
        for raw in stream:
            line = re.sub(r'\x1b\[[0-9;]*m', '', raw)
            if 'printConfig]' not in line:
                continue
            value = line.split('printConfig]', 1)[1].strip()
            if pending:
                if not re.fullmatch(r'\d+', value):
                    raise ValueError('Missing numeric native STA thread report')
                result.append(int(value)); pending = False
            elif value == 'thread_number':
                pending = True
    if pending:
        raise ValueError('Truncated native STA thread configuration report')
    return result
