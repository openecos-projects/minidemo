#!/usr/bin/env python3
"""Audit Sizer log errors independently of ECC's stage-success flag.

This detects observed read failures; an error-free log alone is not a proof
of full SDC semantic coverage. Evidence bytes are frozen by the caller.
"""
import re


def audit_workspace(workspace, steps, evidence_ref):
    rows = []
    for name in ('preplace', 'timing_optimization'):
        paths = sorted(workspace.glob(f'*_{name}_sizer/log/*.log'))
        logs = []
        for path in paths:
            raw = path.read_bytes()
            errors, fanout, scope = [], [], []
            for number, line in enumerate(raw.decode(errors='replace').splitlines(), 1):
                if re.search(r'\[ERROR\b|^Error:', line):
                    errors.append({'line': number, 'text': line})
                if 'preplace:' in line and 'max_fanout' in line:
                    fanout.append({'line': number, 'text': line})
                if line.startswith('ECC_SLEW_SCOPE '):
                    scope.append({'line': number, 'text': line})
            logs.append({'evidence': evidence_ref(path, raw), 'errors': errors,
                         'fanout_loading': fanout, 'slew_scope': scope})
        state = steps.get(name, {}).get('state', 'NotStarted')
        rows.append({'stage': name, 'native_state': state, 'logs': logs,
                     'status': 'OBSERVED_TOOL_ERROR' if any(x['errors'] for x in logs)
                     else 'MISSING_LOG' if state == 'Success' and not logs
                     else 'NO_OBSERVED_LOG_ERROR' if state == 'Success'
                     else 'NOT_COMPLETE'})
    statuses = {r['status'] for r in rows}
    return {'scope': 'Sizer error and constraint-load observations; not full semantic coverage',
            'status': 'OBSERVED_TOOL_ERROR' if 'OBSERVED_TOOL_ERROR' in statuses
            else 'MISSING_LOG' if 'MISSING_LOG' in statuses
            else 'NOT_COMPLETE' if 'NOT_COMPLETE' in statuses
            else 'NO_OBSERVED_LOG_ERROR', 'stages': rows}
