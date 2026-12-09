#!/usr/bin/env python3
"""Snapshot actual ECC stage states; never infer tapeout approval from execution."""
from datetime import datetime, timezone
from collections import deque
import hashlib
import json
import os
from pathlib import Path
import re

ROOT = Path(__file__).resolve().parents[2]


def digest(p):
    result = hashlib.sha256()
    with p.open('rb') as stream:
        while chunk := stream.read(1024 * 1024):
            result.update(chunk)
    return result.hexdigest()


def process_snapshot():
    """Read live argv once; a persisted Ongoing flag is not process evidence."""
    entries, denied = [], 0
    for proc in Path('/proc').iterdir():
        if not proc.name.isdigit() or int(proc.name) == os.getpid():
            continue
        try:
            raw = (proc/'cmdline').read_bytes()
            fields = (proc/'stat').read_text().rsplit(')', 1)[1].split()
            if not raw or fields[0] == 'Z':
                continue
            entries.append({'pid': int(proc.name), 'start_ticks': int(fields[19]),
                            'argv': raw.decode(errors='replace').strip('\0').split('\0')})
        except (FileNotFoundError, ProcessLookupError):
            continue
        except PermissionError:
            denied += 1
    return entries, denied


def workspace_processes(project, workspace, processes):
    def option(args, name, default=None):
        for index, arg in enumerate(args):
            if arg == name:
                return args[index+1] if index+1 < len(args) else default
            if arg.startswith(name+'='):
                return arg[len(name)+1:]
        return default

    matches = []
    for proc in processes:
        args = proc['argv']
        direct = any(a.startswith(str(workspace)+'/') for a in args)
        runner = str(project) in args or option(args, '--project') == str(project)
        if runner:
            if any(a.endswith('/run_bonded_case.py') for a in args):
                runner = workspace.name == 'bonded'
            elif any(a.endswith('/run_case.py') for a in args):
                runner = option(args, '--workspace', 'full') == workspace.name
            elif (args and Path(args[0]).name == 'ecc' and len(args) > 1
                  and args[1] == 'run'):
                # Serial recovery calls native `ecc run --only` directly.
                # A live native run is evidence even without a Python runner;
                # status/report commands for the same project are not runs.
                runner = option(args, '--project') == str(project) and option(args, '--workspace') == workspace.name
            else:
                runner = False
        if direct or runner:
            matches.append({k: proc[k] for k in ['pid', 'start_ticks']})
    return matches


def collect(base, manifest_pattern, processes, process_access_denied):
    rows = []
    # Project roots have a fixed campaign layout. Avoid traversing the large
    # implementation trees merely to rediscover these top-level manifests.
    for manifest in sorted(base.glob(manifest_pattern)):
        # Only campaign project roots, not copied tool origin inputs.
        if not (manifest.parent / "ecc.toml").is_file():
            continue
        project = manifest.parent
        inputs = json.loads(manifest.read_text())
        flows = sorted(project.glob("*/home/flow.json"))
        if not flows:
            rows.append({"project": str(project.relative_to(ROOT)), "workspace": None,
                         "source_sha": inputs["source_sha"], "execution": "NOT_STARTED_OR_CREATION_FAILED"})
        for flow in flows:
            data = json.loads(flow.read_text()); workspace = flow.parent.parent
            steps = [{k:s.get(k) for k in ["name","tool","state","runtime","checklist_status"]}
                     for s in data["steps"]]
            active = [s["name"] for s in steps if s["state"] == "Ongoing"]
            failed = [s["name"] for s in steps if s["state"] in ["Incomplete","Failed","Error"]]
            reasons = []
            for name in failed:
                for log in workspace.glob(f"*_{name}_*/log/*.log"):
                    # Native logs can be large; retain only the four diagnostic
                    # lines the report actually uses rather than loading them.
                    selected = deque(maxlen=4)
                    with log.open(errors="replace") as stream:
                        for line in stream:
                            if any(v in line for v in ["checkpoint timing unavailable", "CTS failed:",
                                                      "RuntimeError:", "invalid command name", "dreamplace failed"]):
                                selected.append(re.sub(r"\x1b\[[0-9;]*m", "", line.rstrip('\r\n')).replace(str(ROOT), "${REPO_ROOT}"))
                    reasons.append({"log":str(log.relative_to(ROOT)),"sha256":digest(log),"diagnostics":list(selected)})
            live = workspace_processes(project, workspace, processes)
            execution = (('RUNNING_PROCESS_OBSERVED' if live else
                          'ONGOING_LIVENESS_UNVERIFIED' if process_access_denied else
                          'INTERRUPTED_NO_LIVE_PROCESS') if active else
                         'INCOMPLETE' if failed else 'FINISHED' if all(s['state']=='Success' for s in steps) else 'NOT_FINISHED')
            if execution == 'NOT_FINISHED':
                # A deliberately bounded floorplan run is a complete checkpoint,
                # not a failed attempt at the entire implementation flow.
                checkpoints = []
                for result in project.glob('attempts/*/result.json'):
                    attempt = json.loads(result.read_text())
                    if attempt.get('workspace') == workspace.name and attempt.get('checkpoint_only'):
                        checkpoints.append(attempt)
                names = [s['name'] for s in steps]
                if checkpoints and 'post_floorplan' in names:
                    boundary = names.index('post_floorplan')+1
                    if (all(s['state'] == 'Success' for s in steps[:boundary])
                            and all(s['state'] == 'Unstart' for s in steps[boundary:])):
                        execution = 'FLOORPLAN_CHECKPOINT_COMPLETE'
            rows.append({"project":str(project.relative_to(ROOT)),"workspace":workspace.name,
                         "source_sha":inputs["source_sha"],"input_manifest_sha256":digest(manifest),
                         "boundary":inputs["design_boundary"],"macro_count_expected":inputs["macro_count_expected"],
                         "execution":execution,"active":active,"failed":failed,"diagnostics":reasons,
                         "observed_processes":live,
                         "flow_sha256":digest(flow),"steps":steps,
                         "signoff_verdict":"NOT_ESTABLISHED_REQUIRES_COVERAGE_AND_ARTIFACT_REVIEW"})
    return rows


def main():
    stamp = datetime.now(timezone.utc).isoformat()
    processes, denied = process_snapshot()
    report = {"schema":2,"captured_utc":stamp,"toolchain_lock_sha256":digest(ROOT/"backend/ecc/toolchain.lock.json"),
              "collector_sha256":digest(Path(__file__)),
              "process_scan_access_denied":denied,
              "cases":collect(ROOT/"build/ecc/projects", "*/*/inputs.json", processes, denied),
              "diagnostics":collect(ROOT/"build/ecc/diagnostics", "*/inputs.json", processes, denied),
              "notice":"Stage execution is not DRC clean or tapeout acceptance. Legacy reports are excluded."}
    out = ROOT/"backend/ecc/reports/campaign_status.json"
    out.write_text(json.dumps(report,indent=2)+'\n')
    lines = ["# ECC 运行快照", "", f"采集时间：{stamp}。此表是阶段状态，不是签核通过报告。", "",
             "| 案例 | 工作区 | 源版本 | 状态 | 当前/失败阶段 |", "|---|---|---|---|---|"]
    for row in report['cases']:
        case=row['project'].removeprefix('build/ecc/projects/')
        stage=', '.join(row.get('active',[]) or row.get('failed',[])) or '—'
        lines.append(f"| {case} | {row['workspace'] or '—'} | {row['source_sha'][:8]} | {row['execution']} | {stage} |")
    lines += ["", "原始命令、约束、日志和产物位于 `build/ecc/`；每个案例保留独立输入与工具哈希。",
              "Ongoing 阶段同时检查 /proc；未观察到相关存活进程时标记中断。进程快照只代表采集时刻。",
              "工具限制及后续处理见 [TOOL_FINDINGS.md](TOOL_FINDINGS.md)。",
              "单 SRAM 微型案例属于诊断，单独记录在 JSON 的 diagnostics 中，不代替任何 SoC 分支。", ""]
    (out.parent/'CAMPAIGN_STATUS.md').write_text('\n'.join(lines))
    print('\n'.join(lines[:5]+lines[6:]))


if __name__ == '__main__':
    main()
