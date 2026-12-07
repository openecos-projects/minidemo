#!/usr/bin/env python3
"""Execute ECC and collect its own signoff evidence, including failed attempts."""
import argparse
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import resource
import shutil
import subprocess
import time
import tomllib

ROOT = Path(__file__).resolve().parents[2]


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def bind_frozen_sdc(project, workspace_name, record):
    """Use ECC's persisted full-SDC compatibility path without changing ECC.

    Fresh projects accept only the five-field template. The workspace loader
    explicitly supports a full SDC in db.INPUT.sdc_path. Record this bridge as
    an input adaptation, separate from unmodified template-flow results.
    """
    workspace = project / workspace_name
    source = project / "mapped_constraints.sdc"
    target = workspace / "origin" / "minidemo_contract.sdc"
    db_path = workspace / "config/db_ecc.json"
    db = json.loads(db_path.read_text())
    adapter_path = workspace / "minidemo_workspace_adapter.json"
    if adapter_path.exists():
        previous = json.loads(adapter_path.read_text())
        if digest(target) != previous["sdc_sha256"] or db["INPUT"]["sdc_path"] != str(target):
            raise ValueError("frozen timing workspace was modified; create a new case")
        if previous["path"] != str(target):
            # ECC forks rebase db paths and copy the audit record. Preserve
            # parent evidence while recording the verified child location.
            inherited = adapter_path.with_suffix(".inherited.json")
            shutil.copyfile(adapter_path, inherited)
            previous = {**previous, "forked_from_path": previous["path"], "path": str(target),
                        "inherited_record_sha256": digest(inherited),
                        "db_before_sha256": digest(db_path), "db_after_sha256": digest(db_path)}
            adapter_path.write_text(json.dumps(previous, indent=2) + "\n")
        record["workspace_adapter"] = previous
        return
    if not source.is_file():
        raise ValueError("missing mapped full SDC")
    original = db_path.read_bytes()
    (project / "db_before_sdc_adapter.json").write_bytes(original)
    shutil.copyfile(source, target)
    db["INPUT"]["sdc_path"] = str(target)
    db_path.write_text(json.dumps(db, indent=2) + "\n")
    adapter = {"method": "ECC existing-workspace full-SDC compatibility loader",
               "tool_modified": False, "sdc_sha256": digest(target),
               "db_before_sha256": hashlib.sha256(original).hexdigest(),
               "db_after_sha256": digest(db_path), "path": str(target),
               "scope": "Only INPUT.sdc_path changed; clocks/IO budgets/exceptions remain source-controlled"}
    adapter_path.write_text(json.dumps(adapter, indent=2) + "\n")
    record["workspace_adapter"] = adapter


def bind_rail_legalization(project, workspace_name, record):
    """Set supported internal DreamPlace options without modifying the tool.

    ECC's public parameter schema does not expose these two fields. Its
    persisted workspace loader and DreamPlace builder accept this namespace.
    Never overwrite an experiment's existing, different settings.
    """
    workspace = project/workspace_name
    params = workspace/'home/params.toml'
    source = params.read_text()
    before = tomllib.loads(source)
    expected = {'m2_pg_rail_legalization_blockage_flag': 1,
                'm2_pg_rail_legalization_mode': 'soft'}
    existing = before['params'].get('dreamplace')
    adapter_path = workspace/'minidemo_rail_adapter.json'
    if existing is not None:
        if any(existing.get(k) != v for k, v in expected.items()):
            raise ValueError('existing DreamPlace rail settings differ; fork a new experiment')
        if not adapter_path.is_file():
            raise ValueError('rail settings exist without their recorded input adapter')
        record['rail_adapter'] = json.loads(adapter_path.read_text())
        return
    if adapter_path.exists():
        raise ValueError('recorded rail settings were removed')
    patched = source+'\n[params.dreamplace]\n'
    patched += 'm2_pg_rail_legalization_blockage_flag = 1\n'
    patched += 'm2_pg_rail_legalization_mode = "soft"\n'
    desired = json.loads(json.dumps(before))
    desired['params']['dreamplace'] = expected
    if tomllib.loads(patched) != desired:
        raise ValueError('rail input adapter changed unrelated parameters')
    adapter = {'method': 'native persisted DreamPlace input options; no binary change',
               'options': expected, 'params_before_sha256': digest(params),
               'runner_sha256': digest(Path(__file__)),
               'scope': 'M2 soft legalization enabled; requires final DRC/LVS/STA validation'}
    temporary = params.with_suffix('.rail.tmp')
    temporary.write_text(patched)
    temporary.replace(params)
    adapter['params_after_sha256'] = digest(params)
    adapter_path.write_text(json.dumps(adapter, indent=2)+'\n')
    record['rail_adapter'] = adapter


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("project", type=Path)
    p.add_argument("--ecc", type=Path, default=ROOT / ".local/ecc_campaign/bin/ecc")
    p.add_argument("--cpus", default="64-79")
    p.add_argument("--workspace", default="full")
    p.add_argument("--resume", action="store_true", help="Continue a recorded ECC fork or failed workspace from its first incomplete step")
    p.add_argument("--floorplan-only", action="store_true",
                   help="Run synthesis through post_floorplan as a checkpoint for audited PAD insertion")
    args = p.parse_args()
    if args.floorplan_only and args.resume:
        p.error('--floorplan-only is for a fresh checkpoint, not a resumed implementation')
    project = args.project.resolve()
    inputs = json.loads((project / "inputs.json").read_text())
    if digest(project / "ecc.toml") != inputs["config_sha256"]:
        raise ValueError("project changed after preparation; use a new source-bound case")
    for filename, key in [("timing_inputs.toml", "timing_input_sha256"),
                          ("constraints.sdc", "constraint_sha256"),
                          ("mapped_constraints.sdc", "mapped_constraint_sha256"),
                          ("io.json", "io_definition_sha256")]:
        if key in inputs and digest(project / filename) != inputs[key]:
            raise ValueError(f"prepared input changed: {filename}")
    for relative, expected in inputs["source_files"].items():
        if digest(Path(inputs["parameters"]["source"]) / relative) != expected:
            raise ValueError(f"source changed after preparation: {relative}")
    for path, expected in inputs['view_sha256'].items():
        if digest(Path(path)) != expected:
            raise ValueError(f'physical/timing view changed after preparation: {path}')
    attempts = project / "attempts"
    attempts.mkdir(exist_ok=True)
    if not args.resume:
        for prior in attempts.glob("*/started.json"):
            saved = json.loads(prior.read_text())
            if saved.get("workspace") == args.workspace:
                print(f"Workspace already attempted: {project.name}/{args.workspace}; use --resume or fork a new experiment", flush=True)
                return
    i = 1
    while (attempts / str(i)).exists():
        i += 1
    out = attempts / str(i)
    out.mkdir()
    record = {"start_utc": datetime.now(timezone.utc).isoformat(),
              "source_sha": inputs["source_sha"], "pdk": inputs["pdk"],
              "config_sha256": inputs["config_sha256"], "input_manifest_sha256": digest(project / "inputs.json"),
              "runner_sha256": digest(Path(__file__).resolve()),
              "toolchain_lock_sha256": digest(ROOT / "backend/ecc/toolchain.lock.json"),
              "cpus": args.cpus, "workspace": args.workspace,
              "checkpoint_only": args.floorplan_only, "commands": []}
    workspace = project / args.workspace
    record["persisted_workspace_inputs"] = {
        str(f.relative_to(workspace)): digest(f)
        for f in [workspace / "home/params.toml", workspace / "home/flow.json", *workspace.glob("config/*.json")]
        if f.is_file()}
    if (project / "project.json").exists():
        record["project_registry_sha256"] = digest(project / "project.json")
    (out / "started.json").write_text(json.dumps(record, indent=2) + "\n")
    env = dict(os.environ, OMP_NUM_THREADS="16", OPENBLAS_NUM_THREADS="1", MKL_NUM_THREADS="16")
    ecc = str(args.ecc.resolve())
    commands = [
        ("version", [ecc, "version"]),
        ("run", ["taskset", "-c", args.cpus, ecc, "run", "--project", str(project),
                 "--workspace", args.workspace, "--plain", *(["--resume"] if args.resume else []),
                 *(["--from", "synthesis", "--to", "post_floorplan"] if args.floorplan_only else [])]),
        ("status", [ecc, "status", "--project", str(project), "--workspace", args.workspace, "--plain"]),
        ("signoff_inspect", [ecc, "signoff", "inspect", "--project", str(project),
                             "--workspace", args.workspace, "--json"]),
    ]
    frozen_sdc = inputs["parameters"].get("frozen_sdc", False)
    rail_legalization = inputs['parameters'].get('m2_rail_legalization', False)
    if (frozen_sdc or rail_legalization or args.floorplan_only) and not (project / args.workspace).exists():
        commands.insert(1, ("workspace_create", [ecc, "workspace", "create", args.workspace,
                                               "--project", str(project), "--plain"]))
    for kind in ("summary", "qor", "checklist"):
        commands.append(("report_" + kind, [ecc, "report", kind, "--project", str(project),
                                            "--workspace", args.workspace, "--plain"]))
    commands.append(("signoff_export", [ecc, "signoff", "export", "--project", str(project),
                                        "--workspace", args.workspace, "-o", str(out / "signoff.tar.gz"), "--plain"]))
    for name, command in commands:
        if name == "run" and frozen_sdc:
            bind_frozen_sdc(project, args.workspace, record)
        if name == 'run' and rail_legalization:
            bind_rail_legalization(project, args.workspace, record)
        print(f"ECC {name}: {project.name} attempt={i}", flush=True)
        start = time.monotonic()
        with (out / f"{name}.log").open("w") as log:
            result = subprocess.run(command, cwd=ROOT, env=env, stdout=log, stderr=subprocess.STDOUT)
        record["commands"].append({"name": name, "argv": command, "exit_code": result.returncode,
                                    "wall_seconds": time.monotonic() - start,
                                    "log_sha256": digest(out / f"{name}.log")})
        (out / "progress.json").write_text(json.dumps(record, indent=2) + "\n")
    usage = resource.getrusage(resource.RUSAGE_CHILDREN)
    record.update(end_utc=datetime.now(timezone.utc).isoformat(), max_child_rss_kib=usage.ru_maxrss,
                  user_cpu_seconds=usage.ru_utime, system_cpu_seconds=usage.ru_stime,
                  verdict=("FLOORPLAN_CHECKPOINT_ONLY_NOT_SIGNOFF" if args.floorplan_only
                           else "REQUIRES_EVIDENCE_REVIEW_NOT_A_TAPEOUT_PASS"))
    (out / "result.json").write_text(json.dumps(record, indent=2) + "\n")
    print(out, flush=True)


if __name__ == "__main__":
    main()
