#!/usr/bin/env python3
"""Collect ECC evidence for selected cases without granting tapeout approval.

Only completed stages contribute metrics. Missing data remain null, including
when a tool stage reports success without producing its required evidence.
Legacy results remain in a separately hashed comparison reference.
"""
import argparse
from contextlib import nullcontext
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import tempfile

from campaign_status import process_snapshot, workspace_processes
from audit_sizer_constraints import audit_workspace

ROOT = Path(__file__).resolve().parents[2]
BRANCHES = ['base', 'i2c', 'plic', 'gpio', 'timer', 'pwm', 'wdg']


def ref(path, data=None):
    # Active workspaces rewrite configs and stage records. Preserve the exact
    # bytes used for this report instead of pointing a historical hash at them.
    # Hash with bounded memory, then verify/reuse an existing snapshot without
    # rewriting its payload. Large repeated SPEF/DEF copies otherwise create
    # avoidable dirty file cache even when Python RSS is small. Keep one source
    # descriptor across passes so atomic source replacement remains consistent.
    path = Path(path)
    observed = str(path.relative_to(ROOT))
    evidence = ROOT/'build/ecc/evidence'
    evidence.mkdir(parents=True, exist_ok=True)
    chunk_size = 1024 * 1024
    temporary = None
    try:
        with (path.open('rb') if data is None else nullcontext()) as source:
            def chunks():
                if source is not None:
                    source.seek(0)
                    while chunk := source.read(chunk_size):
                        yield chunk
                else:
                    view = memoryview(data)
                    for offset in range(0, len(view), chunk_size):
                        # Freeze each bounded chunk even for a caller-supplied
                        # mutable buffer: hashing and writing must see identical
                        # bytes if the caller changes that buffer concurrently.
                        yield bytes(view[offset:offset + chunk_size])

            digest = hashlib.sha256()
            for chunk in chunks():
                digest.update(chunk)
            hexdigest = digest.hexdigest()
            frozen = evidence/hexdigest/path.name
            result = {'path': str(frozen.relative_to(ROOT)), 'sha256': hexdigest,
                      'observed_path': observed}

            if frozen.exists():
                verified = hashlib.sha256()
                with frozen.open('rb') as previous:
                    for expected in chunks():
                        verified.update(expected)
                        if previous.read(len(expected)) != expected:
                            raise ValueError('corrupted evidence snapshot or changed source: '+str(frozen))
                    if previous.read(1):
                        raise ValueError('corrupted evidence snapshot: '+str(frozen))
                if verified.hexdigest() != hexdigest:
                    raise ValueError('source changed while verifying evidence: '+str(path))
                return result

            copied = hashlib.sha256()
            with tempfile.NamedTemporaryFile(dir=evidence, prefix='.snapshot-',
                                             delete=False) as stream:
                temporary = Path(stream.name)
                for chunk in chunks():
                    copied.update(chunk)
                    stream.write(chunk)
            if copied.hexdigest() != hexdigest:
                raise ValueError('source changed while copying evidence: '+str(path))
            frozen.parent.mkdir(parents=True, exist_ok=True)
            try:
                os.link(temporary, frozen)
            except FileExistsError:
                # Another publisher may have finished after the existence
                # check. Verify its bytes before reusing the immutable object.
                with frozen.open('rb') as previous, temporary.open('rb') as snapshot:
                    while True:
                        expected = snapshot.read(chunk_size)
                        if previous.read(chunk_size) != expected:
                            raise ValueError('corrupted evidence snapshot: '+str(frozen))
                        if not expected:
                            break
            return result
    finally:
        if temporary is not None:
            temporary.unlink(missing_ok=True)


def portable(value):
    if isinstance(value, str):
        return value.replace(str(ROOT), '${REPO_ROOT}')
    if isinstance(value, list):
        return [portable(v) for v in value]
    if isinstance(value, dict):
        return {k: portable(v) for k, v in value.items()}
    return value


def collect(label, project, workspace, processes, process_access_denied):
    manifest = project/'inputs.json'
    manifest_bytes = manifest.read_bytes()
    inputs = json.loads(manifest_bytes)
    ws = project/workspace
    evidence = [ref(manifest, manifest_bytes), ref(project/'ecc.toml')]
    flow_path = ws/'home/flow.json'
    flow_bytes = flow_path.read_bytes() if flow_path.exists() else None
    flow = json.loads(flow_bytes) if flow_bytes is not None else {'steps': []}
    if flow_path.exists():
        evidence.append(ref(flow_path, flow_bytes))
    steps = {s['name']: s for s in flow['steps']}
    def read(path):
        if not path.is_file():
            return None
        raw = path.read_bytes()
        data = json.loads(raw)
        evidence.append(ref(path, raw))
        return data
    def feature(step, filename):
        if steps.get(step, {}).get('state') != 'Success':
            return None
        paths = list(ws.glob(f'*_{step}_*/{filename}'))
        if len(paths) > 1:
            raise ValueError(f'ambiguous evidence: {step}/{filename}')
        return read(paths[0]) if paths else None
    metrics, quality = {}, {}
    for step in steps:
        q = feature(step, 'analysis/qor_summary.json')
        if q:
            quality[step] = q['quality_status']
            for gate in q.get('gates', []):
                for m in gate.get('metrics', []):
                    if m['id'] in metrics and metrics[m['id']] != m['actual']:
                        raise ValueError('conflicting metric: '+m['id'])
                    metrics[m['id']] = m['actual']
    syn = feature('synthesis', 'feature/synthesis_stat.json')
    counts = syn['design'] if syn else {}
    final_db = feature('filler', 'feature/filler.db.json')
    sta = feature('sta', 'feature/sta.step.json')
    cts = feature('cts', 'feature/cts.step.json')
    lec_files = list(ws.glob('*_post_route_lec_*/output/*_post_route_lec_result.json'))
    lec = read(lec_files[0]) if len(lec_files) == 1 and steps.get('post_route_lec', {}).get('state') == 'Success' else None
    original = read(project/'bonded_flow/original_lef_drc/result.json')
    delivery = {}
    for name in ['native', 'restored_check']:
        d = read(project/'delivery_audit'/name/'result.json')
        delivery[name] = d['acceptance'] if d else None
    record = read(project/'bonded_flow/record.json')
    active = [k for k, v in steps.items() if v['state'] == 'Ongoing']
    failed = [k for k, v in steps.items() if v['state'] in ['Incomplete', 'Failed', 'Error']]
    # Report upstream floorplan failure even when no bonded workspace exists.
    live = workspace_processes(project, ws, processes)
    ongoing = active or (record and record['status'] == 'RUNNING_NOT_ACCEPTED')
    execution = (('RUNNING_PROCESS_OBSERVED' if live else
                  'ONGOING_LIVENESS_UNVERIFIED' if process_access_denied else
                  'INTERRUPTED_NO_LIVE_PROCESS') if ongoing
                 else 'INCOMPLETE' if failed or (record and record['status'] == 'INCOMPLETE')
                 else 'STAGES_FINISHED_REVIEW_GATES' if steps and all(v['state'] == 'Success' for v in steps.values())
                 else 'NOT_FINISHED')
    configs = [ref(f) for f in sorted((ws/'config').glob('*')) if f.is_file()]
    open_gates = [k for k, v in quality.items() if v != 'pass']
    constraint_audit = audit_workspace(ws, steps, ref)
    return {
        'id': label, 'project': str(project.relative_to(ROOT)), 'workspace': workspace,
        'source_sha': inputs['source_sha'], 'branch': inputs.get('branch'), 'pdk': inputs.get('pdk'),
        'boundary': inputs['design_boundary'], 'parameters': portable(inputs['parameters']),
        'execution': execution, 'active': active, 'failed_stages': failed,
        'observed_processes': live,
        'orchestration_status': record.get('status') if record else None,
        'orchestration_error': record.get('error') if record else None,
        'synthesis_cells_including_sram_io': counts.get('num_cells'),
        'synthesis_instance_area_um2': counts.get('area'),
        'final_instances_including_physical_fillers': final_db['Design Statis']['num_instances'] if final_db else None,
        'layout': final_db['Design Layout'] if final_db else None,
        'cts_quality': cts.get('cts', {}).get('timing_quality') if cts else None,
        'metrics': metrics, 'stage_quality': quality, 'quality_failures': open_gates,
        'sizer_constraint_log_audit': constraint_audit,
        'lec': lec.get('status') if lec else None,
        'sta_coverage': sta['sta']['signoff_metrics']['coverage'] if sta else None,
        'original_lef_drc_count': original['violation_count'] if original else None,
        'gds_delivery': delivery, 'config_evidence': configs, 'evidence': evidence,
        'tapeout_verdict': 'NOT_ESTABLISHED_SEE_SIGNOFF_COVERAGE',
    }


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--case', action='append', help='label=repo-relative-project:workspace; repeat for explicit selection')
    p.add_argument('--output', type=Path, default=ROOT/'backend/ecc/reports/branch_results.json')
    args = p.parse_args()
    selections = args.case or [f'{b}=build/ecc/projects/{b}/chip-bonded-sdc-compatible-100:bonded'
                              for b in BRANCHES]
    rows = []
    processes, denied = process_snapshot()
    for value in selections:
        label, location = value.split('=', 1)
        project, ws = location.rsplit(':', 1)
        rows.append(collect(label, (ROOT/project).resolve(), ws, processes, denied))
    report = {'schema': 2, 'captured_utc': datetime.now(timezone.utc).isoformat(),
              'process_scan_access_denied': denied,
              'collector': ref(Path(__file__)), 'selection': selections,
              'constraint_log_auditor': ref(ROOT/'backend/ecc/audit_sizer_constraints.py'),
              'toolchain_lock': ref(ROOT/'backend/ecc/toolchain.lock.json'),
              'coverage': ref(ROOT/'backend/ecc/reports/signoff_coverage.json'),
              'legacy_reference': ref(ROOT/'backend/ecc/reports/legacy_reference.json'),
              'cases': rows, 'notice': 'Missing metrics are not zero. Execution, native gates and tapeout coverage are separate. Legacy 7T internal/pre-layout PPA cannot be treated as a same-PDK delta against 9T routed chips.'}
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(report, indent=2)+'\n')
    def show(v):
        return '—' if v is None else str(v)
    lines = ['# ECC 分支结果', '', f"采集时间：{report['captured_utc']}。缺失数据用 — 表示，不代表零违例。",
             ('本表汇总显式选定案例，其他参数实验保留在 campaign_status.json 和原始目录。'
              if args.case else '这是修正 SDC 后的固定初始策略基线，保留作历史对照。后续恢复及参数优化的工作区见[当前进度](current_progress.md)。'), '',
             '| 分支 | 执行状态 | 综合实例数 | DRC / 原厂 LEF 复查 | LVS | LEC | setup / hold (ns) | slew / cap / fanout |',
             '|---|---|---:|---|---|---|---|---|']
    for row in rows:
        m = row['metrics']
        status = (', '.join(row['active']) if row['execution'] == 'RUNNING_PROCESS_OBSERVED'
                  and row['active'] else row['execution'])
        values = [row['id'], status, show(row['synthesis_cells_including_sram_io']),
                  show(m.get('drc_count'))+' / '+show(row['original_lef_drc_count']), show(m.get('lvs_count')), show(row['lec']),
                  show(m.get('sta_setup_wns'))+' / '+show(m.get('sta_hold_wns')),
                  ' / '.join(show(m.get('sta_max_'+k+'_violation_count')) for k in ['transition', 'capacitance', 'fanout'])]
        lines.append('| '+' | '.join(values)+' |')
    lines += ['', '实例数包含综合时 SRAM 和信号 IO，不包含之后的物理填充单元。全部案例仍须审核原生 GDS、工艺规则覆盖和可靠性输入；此表不授予流片通过。',
              '源、PDK、配置与证据哈希保存在同名 JSON；旧流程证据见 legacy_reference.json。', '']
    lines.insert(-1, '报告引用的原始文件按内容哈希保存快照，避免后续运行覆盖配置或阶段记录。')
    failed_sdc = [r['id'] for r in rows if r['sizer_constraint_log_audit']['status'] in
                  ['OBSERVED_TOOL_ERROR', 'MISSING_LOG']]
    if failed_sdc:
        lines += ['Sizer 日志审计未通过：'+', '.join(failed_sdc)+
                  '。即使原生阶段显示 Success，也不能视为完整约束下的实现；详见 JSON 的逐阶段错误证据。', '']
    args.output.with_suffix('.md').write_text('\n'.join(lines))
    print('\n'.join(lines))


if __name__ == '__main__':
    main()
