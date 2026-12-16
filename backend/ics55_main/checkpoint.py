"""Seal a completed global route before the first detailed-routing command."""
import json
from pathlib import Path
import sys

from common import sha, verify

SPEFS = tuple(f'route_estimate_{corner}.spef'
              for corner in ('tt', 'ss125', 'ssm40', 'ff125', 'ffm40'))
COPIED = ('pre_detail.odb', 'input.v', *SPEFS)
FILES = (*COPIED, 'rc.tcl', 'config.tcl', 'inputs.json', 'executed_flow.tcl',
         'pre_detail.v', 'global_final_rules.rpt')
STAMP = 'pre_detail.json'


def seal(stage):
    assert not (stage/STAMP).exists(), 'Preserve the original checkpoint'
    verify(json.loads((stage/'inputs.json').read_text()))
    assert 'VIOLATED' not in (stage/'global_final_rules.rpt').read_text()
    hashes = {name: sha(stage/name) for name in FILES}
    temporary = stage/(STAMP+'.tmp')
    with temporary.open('x') as stream:
        json.dump(hashes, stream, indent=2)
    temporary.rename(stage/STAMP)
    print(sha(stage/STAMP))


def check(stage, digest):
    assert digest and sha(stage/STAMP) == digest, 'Missing or changed pre-detail record'
    hashes = json.loads((stage/STAMP).read_text())
    assert set(hashes) == set(FILES), 'Incomplete pre-detail record'
    for name in FILES:
        assert sha(stage/name) == hashes[name], f'Changed pre-detail file: {name}'
    return hashes


if __name__ == '__main__':
    seal(Path(sys.argv[1]))
