"""Keep each mainline run in one directory without moving path-bound evidence."""
import argparse
import json
import os
from pathlib import Path
import re

from common import ROOT, sha


BACKEND_STAGES = ('synthesis', 'chip', 'sta', 'physical', 'post_route',
                  'verification', 'equivalence', 'parasitic_audit')
ARCHIVES = ('mainline', 'pdk_ics55_main')


def run_dir(name):
    if not re.fullmatch(r'[A-Za-z0-9_-]+', name):
        raise ValueError(f'Invalid run name: {name!r}')
    path = ROOT / 'build/runs' / name
    if path.is_symlink():
        raise FileExistsError(f'Expected a run directory: {path}')
    return path


def output_dir(name):
    path = run_dir(name)
    if any((ROOT / 'build' / tree / name).exists() for tree in ARCHIVES):
        raise FileExistsError(f'Preserve archived run {name}. Choose a fresh name.')
    return path


def backend_inputs(name):
    """Use the recorded paths when reconstructing absolute Tcl and command lines."""
    path = run_dir(name)
    original = ROOT / 'build/pdk_ics55_main' / name
    if not original.is_dir():
        if not (path / 'physical').is_symlink():
            return path
        original = (path / 'physical').resolve(strict=True).parent
        record = json.loads((path / 'backend/results.json').read_text())
        if record['backend_run'] != original.name:
            raise ValueError(f'Wrong backend selection: {original}')
    for stage in BACKEND_STAGES:
        link = path / stage
        if (link.exists() or link.is_symlink()) and not link.samefile(original / stage):
            raise ValueError(f'Conflicting backend stage: {link}')
    return original


def link_files(entries):
    """Preflight all relative links, including broken links and previous attempts."""
    pending = {}
    for link, source in entries.items():
        if not source.exists():
            raise FileNotFoundError(source)
        if link.parent.is_symlink() or (link.parent.exists() and not link.parent.is_dir()):
            raise FileExistsError(link.parent)
        if link.is_symlink() and link.exists() and link.samefile(source):
            continue
        if link.is_symlink() or link.exists():
            raise FileExistsError(link)
        pending[link] = source
    for link, source in pending.items():
        link.parent.mkdir(parents=True, exist_ok=True)
        link.symlink_to(os.path.relpath(source, link.parent))


def backend_links(base, backend):
    if base == backend:
        return {}
    return {base / stage: backend / stage for stage in BACKEND_STAGES}


def drc_links(base, backend, drc):
    drc = drc.resolve(strict=True)
    summary = json.loads((drc / 'summary.json').read_text())
    layout = drc / 'metal/rv32_soc.gds'
    if sha(layout) != summary['gds_sha256']:
        raise ValueError('GDS does not match the DRC summary')
    inputs = {}
    for line in (drc / 'inputs.sha256').read_text().splitlines():
        digest, name = line.split('  ', 1)
        inputs[(ROOT / name).resolve()] = digest
    for item in ('physical/pre_detail.odb', 'physical/config.tcl', 'physical/routed.def',
                 'physical/routed.v', 'post_route/estimated.spef'):
        path = (backend / item).resolve(strict=True)
        if inputs.get(path) != sha(path):
            raise ValueError(f'DRC input mismatch: {path}')
    entries = {base / 'gds/rv32_soc.gds': layout,
               base / 'gds/unfilled.gds': drc / 'route/rv32_soc.gds'}
    if drc != base / 'drc':
        entries[base / 'drc'] = drc
    return entries


def index_run(name, drc=None):
    """Expose completed stages, including partial runs, without asserting acceptance."""
    base = run_dir(name)
    entries = {}
    for tree in ARCHIVES:
        original = ROOT / 'build' / tree / name
        if original.is_dir():
            for child in original.iterdir():
                if base / child.name in entries:
                    raise FileExistsError(f'Ambiguous archived stage: {child.name}')
                entries[base / child.name] = child
    if not entries and not base.is_dir():
        raise FileNotFoundError(base)
    if drc is not None:
        entries.update(drc_links(base, backend_inputs(name), drc))
    link_files(entries)
    return base


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--run', required=True)
    parser.add_argument('--drc', type=Path, help='Completed ICS55 screen directory')
    args = parser.parse_args()
    print(index_run(args.run, args.drc))
