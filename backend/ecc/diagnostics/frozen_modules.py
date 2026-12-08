"""Read Python modules from an unmodified ECC PyInstaller distribution.

Only for isolated native-component diagnostics launched with Python 3.11.
The normal ECC command/flow does not import this adapter.
"""
import importlib.abc
import importlib.util
from pathlib import Path
import sys


def install(internal, archive_reader):
    internal, archive_reader = Path(internal).resolve(), Path(archive_reader).resolve()
    sys.path.insert(0, str(archive_reader))
    from PyInstaller.archive.readers import CArchiveReader
    executable = internal.parent / 'ecc'
    archive = CArchiveReader(str(executable)).open_embedded_archive('PYZ.pyz')

    class FrozenModules(importlib.abc.MetaPathFinder, importlib.abc.Loader):
        def find_spec(self, fullname, path=None, target=None):
            entry = archive.toc.get(fullname)
            if entry is None or entry[0] not in (0, 1, 3):
                return None
            if entry[0] == 3:
                spec = importlib.machinery.ModuleSpec(fullname, None, is_package=True)
                spec.submodule_search_locations = [str(internal.joinpath(*fullname.split('.')))]
                return spec
            package = entry[0] == 1
            origin = internal.joinpath(*fullname.split('.'))
            origin = origin / '__init__.py' if package else origin.with_suffix('.py')
            spec = importlib.util.spec_from_loader(fullname, self, origin=str(origin), is_package=package)
            spec.has_location = True
            if package:
                spec.submodule_search_locations = [str(origin.parent)]
            return spec

        def create_module(self, spec):
            return None

        def exec_module(self, module):
            exec(archive.extract(module.__name__), module.__dict__)

    sys.meta_path.insert(0, FrozenModules())
    sys.path.insert(0, str(internal))
    return executable
