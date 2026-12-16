#!/usr/bin/env python3
"""Build only from content-matched sources, commands and tool executables."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import shlex
import shutil
import subprocess
import tempfile

ROOT = Path(__file__).resolve().parents[2]


def sha(path):
    digest = hashlib.sha256()
    with Path(path).open('rb') as stream:
        while block := stream.read(1024 * 1024):
            digest.update(block)
    return digest.hexdigest()


def executable(name):
    path = shutil.which(name)
    if path is None:
        raise RuntimeError(f'Executable unavailable: {name}')
    return Path(path).resolve()


def source_files(command, root=None, include_build_files=True):
    """Follow nested filelists and quoted HDL/C/C++ includes before compiling."""
    root = ROOT if root is None else Path(root)
    files = set()
    directories = {root}
    scanned_lists = set()

    def absolute(path):
        return (root / path).resolve()

    def arguments(tokens):
        i = 0
        while i < len(tokens):
            token = tokens[i]
            if token == '-f':
                i += 1
                path = absolute(tokens[i])
                files.add(path)
                if path not in scanned_lists:
                    scanned_lists.add(path)
                    for line in path.read_text().splitlines():
                        arguments(shlex.split(line.split('//', 1)[0], comments=True))
            elif token.startswith('+incdir+'):
                directories.update(absolute(p) for p in token[8:].split('+'))
            elif token == '-I':
                i += 1
                directories.add(absolute(tokens[i]))
            elif token.startswith('-I'):
                directories.add(absolute(token[2:]))
            elif token in ['-CFLAGS', '-MAKEFLAGS']:
                i += 1
                arguments(shlex.split(tokens[i]))
            elif not token.startswith(('-', '+')):
                path = absolute(token)
                if path.is_file() and path.suffix in {'.sv', '.v', '.vh', '.svh', '.cpp', '.c', '.h', '.hpp', '.S', '.ld', '.vlt'}:
                    files.add(path)
            i += 1

    arguments(command[1:])
    # Linker scripts are passed in a comma-separated GCC -Wl argument.
    for token in command:
        if token.startswith('-Wl,'):
            pieces = token.split(',')
            for index, value in enumerate(pieces[:-1]):
                if value == '-T':
                    files.add(absolute(pieces[index + 1]))
    if include_build_files:
        files.update(root / p for p in ['Makefile', 'sim/rv32/Makefile', 'sim/rv32/build.py'])
    pending = list(files)
    seen = set()
    while pending:
        path = pending.pop()
        if path in seen:
            continue
        seen.add(path)
        if not path.is_file():
            raise RuntimeError(f'Missing compilation input: {path}')
        # Includes in commented vendor examples are not compilation inputs.
        content = re.sub(r'/\*.*?\*/|//[^\n]*', '', path.read_text(), flags=re.S)
        for name in re.findall(r'(?:`include|#\s*include)\s*"([^"]+)"', content):
            matches = [p / name for p in [path.parent, *sorted(directories)] if (p / name).is_file()]
            if matches:
                included = matches[0].resolve()
                files.add(included)
                pending.append(included)
            elif not (name.startswith('verilated') or re.fullmatch(r'V\w+\.h', name)):
                raise RuntimeError(f'Unresolved include {name} in {path}')
    return sorted(files)


def verilator_command(command):
    """Pass the same compiler and linker drivers to Make that we fingerprint."""
    flags = []
    actual = []
    tokens = iter(command)
    for token in tokens:
        if token == '-MAKEFLAGS':
            flags.extend(shlex.split(next(tokens)))
        else:
            actual.append(token)
    drivers = {}
    other = []
    for flag in flags:
        key, sep, value = flag.partition('=')
        if sep and key in ('CXX', 'LINK'):
            drivers[key] = value
        else:
            other.append(flag)
    cxx = drivers.get('CXX') or os.environ.get('CXX') or 'g++'
    link = drivers.get('LINK') or os.environ.get('LINK') or cxx
    # Keep the invocation name (e.g. clang++) even when it is a symlink.
    paths = []
    for name in (cxx, link):
        path = shutil.which(name)
        if path is None:
            raise RuntimeError(f'Executable unavailable: {name}')
        paths.append(Path(path).absolute())
    other.extend([f'CXX={paths[0]}', f'LINK={paths[1]}'])
    return [*actual, '-MAKEFLAGS', shlex.join(other)], paths


def snapshot(command, profile, runtime_inputs=()):
    tool = executable(command[0])
    tools = [tool]
    if profile != 'firmware':
        command, drivers = verilator_command(command)
        tools.extend(drivers)
        companion = tool.with_name('verilator_bin')
        if companion.is_file():
            tools.append(companion)
    sources={str(p.relative_to(ROOT)): sha(p) for p in source_files(command)}
    runtime_inputs=[Path(p).resolve() for p in runtime_inputs]
    for path in runtime_inputs:
        assert path.is_file() and path.is_relative_to(ROOT),path
        sources[str(path.relative_to(ROOT))]=sha(path)
    return {
        'profile': profile, 'command': list(command),
        'sources': sources,'runtime_inputs':[str(p) for p in runtime_inputs],
        'tools': {str(p): sha(p) for p in tools},
        'environment': {k: os.environ.get(k) for k in ['VERILATOR_ROOT', 'CXX', 'LINK', 'CXXFLAGS', 'CPPFLAGS', 'CFLAGS', 'LDFLAGS']},
    }


def manifest_path(binary):
    return binary.with_name(binary.name + '.manifest.json')


def validate_binary(binary):
    binary = Path(binary).resolve()
    record = json.loads(manifest_path(binary).read_text())
    expected = record['inputs']
    assert snapshot(expected['command'], expected['profile'],expected.get('runtime_inputs',[])) == expected, 'Compiled input mismatch'
    assert sha(binary) == record['binary_sha256'], 'Compiled binary mismatch'
    assert sha(binary.with_name(binary.name + '.build.log')) == record['build_log_sha256'], 'Build log mismatch'
    return record


def build(binary, command, profile, runtime_inputs=()):
    binary = binary.resolve()
    assert binary.is_relative_to(ROOT / 'build'), 'Build output must be inside repository build/'
    inputs = snapshot(command, profile,runtime_inputs)
    try:
        record = validate_binary(binary)
        if record['inputs'] == inputs:
            print(f'BUILD_CACHE_VALID {profile} {binary.name}')
            return record
    except (OSError, ValueError, AssertionError, RuntimeError):
        pass
    # An unsuccessful rebuild cannot retain a valid acceptance stamp.
    manifest_path(binary).unlink(missing_ok=True)
    binary.parent.mkdir(parents=True, exist_ok=True)
    scratch = None
    actual = list(inputs['command'])
    if profile != 'firmware':
        index = actual.index('--Mdir') + 1
        assert Path(actual[index]).resolve() == binary.parent
        scratch = Path(tempfile.mkdtemp(prefix=binary.parent.name + '-compile-', dir=binary.parent.parent))
        actual[index] = str(scratch)
    log = binary.with_name(binary.name + '.build.log')
    with log.open('w') as stream:
        stream.write(shlex.join(actual) + '\n')
        stream.flush()
        result = subprocess.run(actual, cwd=ROOT, stdout=stream, stderr=subprocess.STDOUT)
    if result.returncode:
        raise RuntimeError(f'Compilation failed ({result.returncode}): {log}\n{log.read_text()[-3000:]}')
    assert snapshot(command, profile,runtime_inputs) == inputs, 'Inputs changed during compilation'
    if scratch is not None:
        built = scratch / binary.name
        assert built.is_file(), built
        os.replace(built, binary)
        # Intermediate files are not used as an independent cache; source hashes
        # govern the complete compile. Keep failure directories for diagnosis.
        shutil.rmtree(scratch)
    assert binary.is_file()
    record = {'schema': 1, 'status': 'PASS_COMPILED_INPUTS', 'inputs': inputs,
              'binary_sha256': sha(binary), 'build_log_sha256': sha(log)}
    destination = manifest_path(binary)
    temporary = destination.with_suffix('.tmp')
    temporary.write_text(json.dumps(record, indent=2) + '\n')
    os.replace(temporary, destination)
    print(f'BUILD_INPUTS_PASS {profile} {binary.name}')
    return record


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--profile', choices=['rtl', 'vendor', 'chip', 'firmware'])
    parser.add_argument('--binary', type=Path, required=True)
    parser.add_argument('--check', action='store_true')
    parser.add_argument('--runtime-input', action='append', default=[], type=Path)
    parser.add_argument('command', nargs=argparse.REMAINDER)
    args = parser.parse_args()
    if args.check:
        validate_binary(args.binary)
        print('COMPILED_INPUTS_VALID')
    else:
        command = args.command[1:] if args.command[:1] == ['--'] else args.command
        assert args.profile and command
        build(args.binary, command, args.profile,args.runtime_input)


if __name__ == '__main__':
    main()
