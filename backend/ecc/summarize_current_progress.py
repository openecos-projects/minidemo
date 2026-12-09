#!/usr/bin/env python3
"""Collect explicit current branch workspaces without mixing physical candidates.

Only completed stages provide quality metrics. Original-macro DRC is accepted
as a row's evidence only when its input hash matches that exact filled DEF.
Partial corner reports show progress, not whole-chip STA coverage or closure.
Different physical experiments and tool phases are not a controlled PPA delta.
"""
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path

from campaign_status import process_snapshot, workspace_processes
from summarize_results import ref

ROOT = Path(__file__).resolve().parents[2]


def sha(path):
    digest = hashlib.sha256()
    with path.open('rb') as stream:
        while chunk := stream.read(1024**2):
            digest.update(chunk)
    return digest.hexdigest()


def read(path):
    with path.open('rb') as stream:
        raw = stream.read(2*1024**2+1)
    if len(raw) > 2*1024**2:
        raise ValueError('Refuse unbounded JSON parsing: '+str(path))
    return json.loads(raw), ref(path, raw)


def original_drc_for_layout(result, filled):
    if not result.is_file():
        return {'status': 'MISSING', 'count': None}
    data, evidence = read(result)
    if not filled.is_file():
        return {'status': 'NO_SELECTED_FILLED_LAYOUT', 'count': None, 'evidence': evidence}
    digest = sha(filled)
    if data.get('input_def_sha256') != digest or data.get('macro_view_role') != 'original':
        return {'status': 'REJECTED_SCOPE_MISMATCH', 'count': None, 'evidence': evidence,
                'selected_filled_def_sha256': digest}
    calls = data.get('calls', [])
    if (not any(c.get('name') == 'run_drc' for c in calls)
            or not all(c.get('result') is True for c in calls)
            or not data.get('original_macro_lef_sha256')
            or data.get('macro_lef_sha256') != data['original_macro_lef_sha256']):
        return {'status': 'REJECTED_INCOMPLETE_NATIVE_CHECK', 'count': None,
                'evidence': evidence, 'selected_filled_def_sha256': digest}
    return {'status': 'MATCHED_EXACT_FILLED_DEF', 'count': data['violation_count'],
            'evidence': evidence, 'selected_filled_def_sha256': digest,
            'native_binary_sha256': data['native_binary_sha256']}


def collect(selection, processes, denied):
    project = ROOT/selection['project']
    workspace = project/selection['workspace']
    preferred_ready = (workspace/'home/flow.json').is_file()
    if not preferred_ready and 'fallback_workspace' in selection:
        workspace = project/selection['fallback_workspace']
    manifest, manifest_ref = read(project/'inputs.json')
    flow, flow_ref = read(workspace/'home/flow.json')
    steps = {s['name']: s for s in flow['steps']}
    evidence, metrics, quality = [], {}, {}

    def stage_file(stage, suffix):
        if steps.get(stage, {}).get('state') != 'Success':
            return None
        matches = list(workspace.glob('*_'+stage+'_*/'+suffix))
        if len(matches) > 1:
            raise ValueError('Ambiguous stage file: '+stage+'/'+suffix)
        if not matches:
            return None
        data, frozen = read(matches[0]); evidence.append(frozen)
        return data

    for stage in ['drc', 'lvs', 'sta', 'antenna_check']:
        q = stage_file(stage, 'analysis/qor_summary.json')
        if q:
            quality[stage] = q['quality_status']
            for gate in q.get('gates', []):
                for metric in gate.get('metrics', []):
                    if metric['id'] in metrics and metrics[metric['id']] != metric['actual']:
                        raise ValueError('Conflicting metric: '+metric['id'])
                    metrics[metric['id']] = metric['actual']
    syn = stage_file('synthesis', 'feature/synthesis_stat.json')
    filled_db = stage_file('filler', 'feature/filler.db.json')
    lec = stage_file('post_route_lec', 'output/*_post_route_lec_result.json')
    filled = workspace/'13_filler_ecc/output'/('minidemo_'+selection['id']+'_filler.def.gz')
    original = (original_drc_for_layout(ROOT/selection['original_macro_drc'], filled)
                if 'original_macro_drc' in selection else {'status': 'NOT_SELECTED', 'count': None})
    active = [n for n,s in steps.items() if s['state'] == 'Ongoing']
    failed = [n for n,s in steps.items() if s['state'] in ['Incomplete', 'Failed', 'Error']]
    live = workspace_processes(project, workspace, processes)
    execution = ('RUNNING_PROCESS_OBSERVED' if live and active else
                 'RELATED_PROCESS_OBSERVED_NO_ACTIVE_NATIVE_STAGE' if live else
                 'ONGOING_LIVENESS_UNVERIFIED' if active and denied else
                 'INTERRUPTED_NO_LIVE_PROCESS' if active else
                 'INCOMPLETE' if failed else 'NO_ACTIVE_STAGE')
    corners, unreadable = [], []
    for path in sorted(workspace.glob('19_sta_ecc/feature/*/*/qor_summary.json')):
        try:
            data, frozen = read(path)
        except json.JSONDecodeError:
            unreadable.append(str(path.relative_to(ROOT)))
            continue
        corners.append({'corner': str(path.parent.relative_to(workspace/'19_sta_ecc/feature')), 'evidence': frozen})
    fallback = None
    sta_log = workspace/'19_sta_ecc/log/sta.log'
    if sta_log.is_file():
        frozen = ref(sta_log)
        with (ROOT/frozen['path']).open(errors='replace') as stream:
            warning = next((line.strip() for line in stream if 'nonbounding RC fallback' in line), None)
        fallback = {'observed': warning is not None, 'first_warning': warning, 'log': frozen,
                    'limit': 'Absence in this snapshot is not a proof of RC solver correctness.'}
    sta = stage_file('sta', 'feature/sta.step.json')
    coverage = sta['sta']['signoff_metrics']['coverage'] if sta else None
    details = ROOT/'backend/ecc/reports'/selection['details']
    return {'id': selection['id'], 'project': selection['project'], 'workspace': workspace.name,
            'preferred_workspace_pending': not preferred_ready,
            'source_sha': manifest['source_sha'], 'pdk': manifest['pdk'],
            'manifest': manifest_ref, 'flow': flow_ref, 'execution': execution,
            'active': active, 'failed': failed, 'observed_processes': live,
            'native_states': {n:s['state'] for n,s in steps.items()},
            'synthesis_instances': syn['design'].get('num_cells') if syn else None,
            'filled_instances': filled_db['Design Statis']['num_instances'] if filled_db else None,
            'metrics': metrics, 'stage_quality': quality, 'original_macro_drc': original,
            'lec': lec.get('status') if lec else None,
            'available_corner_reports': len(corners), 'corner_reports': corners,
            'transient_unreadable_corner_files': unreadable, 'native_completed_sta_coverage': coverage,
            'rc_fallback': fallback, 'stage_evidence': evidence, 'details': ref(details),
            'config_evidence': [ref(path) for path in sorted((workspace/'config').glob('*')) if path.is_file()],
            'project_configuration': ref(project/'ecc.toml'),
            'tapeout_verdict': 'NOT_ESTABLISHED_REQUIRES_FULL_COVERAGE_AND_ARTIFACT_REVIEW'}


def main():
    selection_path = ROOT/'backend/ecc/current_report_cases.json'
    selection, selection_ref = read(selection_path)
    processes, denied = process_snapshot()
    rows = [collect(c, processes, denied) for c in selection['cases']]
    assert [r['id'] for r in rows] == ['base', 'i2c', 'plic', 'gpio', 'timer', 'pwm', 'wdg']
    report = {'schema': 1, 'captured_utc': datetime.now(timezone.utc).isoformat(), 'scope': __doc__,
              'selection': selection_ref, 'collector': ref(Path(__file__).resolve()),
              'process_matcher': ref(ROOT/'backend/ecc/campaign_status.py'),
              'process_scan_access_denied': denied,
              'tool_locks': [ref(ROOT/'backend/ecc'/name) for name in ['toolchain.lock.json', 'toolchain.20261208.lock.json']],
              'tool_phase_scope': 'Original synthesis/front-end20261207. Incremental recovery/control reports retain their exact implementation versions; I2C main full flow20261207 includes additional20261208 original-macro DRC. Per-control locks and artifacts are authoritative. No pure tool or PPA delta is inferred.',
              'resource_controls': ref(ROOT/'backend/ecc/reports/resource_management.json'),
              'coverage': ref(ROOT/'backend/ecc/reports/signoff_coverage.json'),
              'legacy_reference': ref(ROOT/'backend/ecc/reports/legacy_reference.json'), 'cases': rows}
    out = ROOT/'backend/ecc/reports/current_progress.json'
    out.write_text(json.dumps(report, indent=2)+'\n')
    def show(value):
        return '—' if value is None else str(value)
    lines = ['# ECC 七分支当前进度', '', '采集时间：'+report['captured_utc']+'。各行选定工作区和源 SHA 见 JSON；不同布局实验不构成受控 PPA 对比。', '',
        '| 分支 | 当前阶段 | 综合 / 含填充实例 | 填充后 DRC / 原厂宏复查 | LVS | LEC | STA 已有角报告 | 完整 STA setup / hold（ns） |',
        '|---|---|---:|---|---|---|---|---|']
    for row in rows:
        stage = ', '.join(row['active']) if row['execution']=='RUNNING_PROCESS_OBSERVED' else row['execution']
        if row['preferred_workspace_pending']: stage += '；恢复工作区待运行'
        metrics = row['metrics']
        lines.append('| '+' | '.join([row['id'], stage,
            show(row['synthesis_instances'])+' / '+show(row['filled_instances']),
            show(metrics.get('drc_count'))+' / '+show(row['original_macro_drc']['count']),
            show(metrics.get('lvs_count')),show(row['lec']),str(row['available_corner_reports'])+' / 17',
            show(metrics.get('sta_setup_wns'))+' / '+show(metrics.get('sta_hold_wns'))])+' |')
    fallback_cases = [('I²C' if r['id']=='i2c' else r['id'].upper()) for r in rows
                      if r['rc_fallback'] and r['rc_fallback']['observed']]
    fallback_note = ('、'.join(fallback_cases)+' 已观察到非保守 RC 回退，原生时序数值不能当作合格签核或 Fmax。'
                     if fallback_cases else '本次日志快照尚未观察到非保守 RC 回退，不能据此证明 RC 求解器正确。')
    lines += ['', '— 表示该选定工作区没有可用的已完成阶段指标，不代表零违例。角报告数量只表示进度；完整 STA 还需原生覆盖检查。',
              '所有分支均未获得可流片结论。'+fallback_note+'物理 DRC/LVS 与器件级、工艺 deck 检查的范围不同。',
              'base 的路由组件对照，以及 GPIO/Timer/PWM 的布线前检查不混入填充后 DRC 列。最新队列和分阶段工作见[资源管理](resource_management.json)，布局诊断见[评估说明](ASSESSMENT.md)。',
              '原固定参数矩阵保留在[基线结果](branch_results.md)。ECC 报告与旧工具、旧 PDK 结果分别保存，不能直接作面积或频率提升比例。', '']
    out.with_suffix('.md').write_text('\n'.join(lines))
    print('\n'.join(lines))


if __name__ == '__main__':
    main()
