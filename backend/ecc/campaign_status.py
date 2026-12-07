#!/usr/bin/env python3
"""Snapshot actual ECC stage states; never infer tapeout approval from execution."""
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import re

ROOT = Path(__file__).resolve().parents[2]


def digest(p):
    return hashlib.sha256(p.read_bytes()).hexdigest()


def collect(base, manifest_pattern):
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
                    lines = log.read_text(errors="replace").splitlines()
                    selected = [re.sub(r"\x1b\[[0-9;]*m", "", line).replace(str(ROOT), "${REPO_ROOT}") for line in lines
                                if any(v in line for v in ["checkpoint timing unavailable", "CTS failed:",
                                                          "RuntimeError:", "invalid command name", "dreamplace failed"])]
                    reasons.append({"log":str(log.relative_to(ROOT)),"sha256":digest(log),"diagnostics":selected[-4:]})
            execution = "RUNNING" if active else "INCOMPLETE" if failed else "FINISHED" if all(s["state"]=="Success" for s in steps) else "NOT_FINISHED"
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
                         "flow_sha256":digest(flow),"steps":steps,
                         "signoff_verdict":"NOT_ESTABLISHED_REQUIRES_COVERAGE_AND_ARTIFACT_REVIEW"})
    return rows


def main():
    stamp = datetime.now(timezone.utc).isoformat()
    report = {"schema":1,"captured_utc":stamp,"toolchain_lock_sha256":digest(ROOT/"backend/ecc/toolchain.lock.json"),
              "collector_sha256":digest(Path(__file__)),
              "cases":collect(ROOT/"build/ecc/projects", "*/*/inputs.json"),
              "diagnostics":collect(ROOT/"build/ecc/diagnostics", "*/inputs.json"),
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
              "工具限制及后续处理见 [TOOL_FINDINGS.md](TOOL_FINDINGS.md)。",
              "单 SRAM 微型案例属于诊断，单独记录在 JSON 的 diagnostics 中，不代替任何 SoC 分支。", ""]
    (out.parent/'CAMPAIGN_STATUS.md').write_text('\n'.join(lines))
    print('\n'.join(lines[:5]+lines[6:]))


if __name__ == '__main__':
    main()
