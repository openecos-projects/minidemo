"""Local old_release inputs; source list shared with the simulation Makefile."""
import hashlib
import pathlib
HERE = pathlib.Path(__file__).resolve().parent
ROOT = HERE.parent
BUILD = ROOT / 'build/soc_tests'
def sha(p):
    return hashlib.sha256(pathlib.Path(p).read_bytes()).hexdigest()
def entries():
    return [s.strip() for s in (ROOT/'rtl/filelist.f').read_text().splitlines()
            if s.strip() and not s.lstrip().startswith('//')]
def sources(variant=None):
    return [ROOT/s for s in entries() if not s.startswith('+')]
def includes(variant=None):
    return [ROOT/s.removeprefix('+incdir+') for s in entries() if s.startswith('+incdir+')]
def source_hashes(variant=None):
    files = [*sorted((ROOT/'rtl').rglob('*.v')), *sorted((ROOT/'rtl').rglob('*.sv')),
             ROOT/'rtl/filelist.f', pathlib.Path(__file__)]
    return {str(p): sha(p) for p in files}
