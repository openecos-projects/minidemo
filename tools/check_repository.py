#!/usr/bin/env python3
"""Audit source portability, Python syntax, Markdown links and RTL filelists."""
import ast
from pathlib import Path
import re
import shlex
import subprocess
from urllib.parse import unquote

ROOT = Path(__file__).resolve().parents[1]


def main():
    raw = subprocess.check_output(['git', 'ls-files', '-z', '--cached', '--others', '--exclude-standard'], cwd=ROOT)
    names = sorted(set(raw.decode().split('\0')) - {''})
    errors = []
    checked = 0
    # Lists included with -f inherit the caller's working directory. Discover
    # root-relative nested lists before checking standalone IP-relative lists.
    root_lists = {name for name in names if name.endswith('.f') and not name.startswith('ip/')}
    pending = list(root_lists)
    while pending:
        source = ROOT / pending.pop()
        if not source.is_file():
            continue
        for line in source.read_text().splitlines():
            tokens = shlex.split(line.split('//', 1)[0].split('#', 1)[0])
            for index, token in enumerate(tokens[:-1]):
                if token == '-f' and tokens[index+1] not in root_lists:
                    root_lists.add(tokens[index+1])
                    pending.append(tokens[index+1])
    # Do not record user home, NFS, or temporary install paths in source.
    local_path = re.compile(r'/(?:nfs|home|tmp)/[A-Za-z0-9_./-]+')
    private_url = re.compile(r'https?://(?:10\.\d+\.\d+\.\d+|192\.168\.\d+\.\d+|172\.(?:1[6-9]|2\d|3[01])\.\d+\.\d+)')
    for name in names:
        path = ROOT / name
        if not path.is_file():
            continue
        if name.startswith('old_release/'):
            errors.append(name + ': release copies belong in tagged history')
        data = path.read_bytes()
        if b'\0' in data:
            continue
        try:
            content = data.decode('utf-8')
        except UnicodeDecodeError:
            continue
        checked += 1
        for lineno, line in enumerate(content.splitlines(), 1):
            if local_path.search(line) or private_url.search(line):
                errors.append(f'{name}:{lineno}: machine-specific path/address')
        if path.suffix == '.py':
            try:
                ast.parse(content, filename=name)
            except SyntaxError as exc:
                errors.append(str(exc))
        if path.suffix == '.md':
            for target in re.findall(r'!?\[[^\]]*\]\(([^)]+)\)', content):
                target = target.split(' ', 1)[0].strip('<>')
                if re.match(r'^[a-zA-Z][a-zA-Z0-9+.-]*:', target) or target.startswith('#'):
                    continue
                destination = unquote(target.split('#', 1)[0])
                if destination and not (path.parent / destination).exists():
                    errors.append(f'{name}: broken link {destination}')
        if path.suffix == '.f':
            base = ROOT if name in root_lists else path.parent
            for line in content.splitlines():
                line = line.split('//', 1)[0].split('#', 1)[0].strip()
                if not line:
                    continue
                tokens = shlex.split(line)
                for token in tokens:
                    if token.startswith('+incdir+'):
                        targets = token[len('+incdir+'):].split('+')
                    elif token.startswith(('+', '-')):
                        continue
                    else:
                        targets = [token]
                    for target in targets:
                        if not (base / target).exists():
                            errors.append(f'{name}: missing filelist input {target}')
    for error in errors:
        print(error)
    print(f'REPOSITORY_CHECK {"FAIL" if errors else "PASS"}: {checked} text files, {len(errors)} issues')
    return bool(errors)


if __name__ == '__main__':
    raise SystemExit(main())
