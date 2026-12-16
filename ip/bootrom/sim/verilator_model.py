#!/usr/bin/env python3
"""Derive a fail-closed two-state model without modifying the compiler output."""
import hashlib,json,re
from pathlib import Path
ROOT=Path(__file__).resolve().parents[3]
NAME='ics55_ecos_rom_1024x32_m8_b1_vt1_ports'
ROM=ROOT/'lib/rom'/NAME

def generate(output):
    source=ROM/(NAME+'.v');text=source.read_text()
    record=json.loads((ROM/'artifact_manifest.json').read_text())
    assert hashlib.sha256(source.read_bytes()).hexdigest()==record['files'][source.name]
    # Every known ten-bit address is in range. Unknown-address cancellation
    # remains the original four-state model's responsibility. Reject this
    # branch explicitly instead of silently dropping its unsupported disable.
    assert re.search(r'parameter Words\s*=\s*1024;',text) and re.search(r'parameter Addr\s*=\s*10;',text)
    old='disable EVQ_ACTIVE;'
    assert text.count(old)==1
    replacement='$fatal(1, "ROM_INVALID_ADDRESS_REQUIRES_FOUR_STATE_MODEL");'
    output=Path(output);output.write_text('// Generated simulator adapter; original model remains unchanged.\n'+text.replace(old,replacement))
    return output
