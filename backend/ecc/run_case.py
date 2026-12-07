#!/usr/bin/env python3
"""Execute ECC and collect its own signoff evidence, including failed attempts."""
import argparse
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import resource
import subprocess
import time

ROOT = Path(__file__).resolve().parents[2]


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("project", type=Path)
    p.add_argument("--ecc", type=Path, default=ROOT / ".local/ecc_campaign/bin/ecc")
    p.add_argument("--cpus", default="64-79")
    p.add_argument("--workspace", default="full")
    args = p.parse_args()
    project = args.project.resolve()
    inputs = json.loads((project / "inputs.json").read_text())
    if digest(project / "ecc.toml") != inputs["config_sha256"]:
        raise ValueError("project changed after preparation; use a new source-bound case")
    attempts = project / "attempts"
    attempts.mkdir(exist_ok=True)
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
              "cpus": args.cpus, "workspace": args.workspace, "commands": []}
    (out / "started.json").write_text(json.dumps(record, indent=2) + "\n")
    env = dict(os.environ, OMP_NUM_THREADS="16", OPENBLAS_NUM_THREADS="1", MKL_NUM_THREADS="16")
    ecc = str(args.ecc.resolve())
    commands = [
        ("version", [ecc, "version"]),
        ("run", ["taskset", "-c", args.cpus, ecc, "run", "--project", str(project),
                 "--workspace", args.workspace, "--plain"]),
        ("status", [ecc, "status", "--project", str(project), "--workspace", args.workspace, "--plain"]),
        ("signoff_inspect", [ecc, "signoff", "inspect", "--project", str(project),
                             "--workspace", args.workspace, "--json"]),
    ]
    for kind in ("summary", "qor", "checklist"):
        commands.append(("report_" + kind, [ecc, "report", kind, "--project", str(project),
                                            "--workspace", args.workspace, "--plain"]))
    commands.append(("signoff_export", [ecc, "signoff", "export", "--project", str(project),
                                        "--workspace", args.workspace, "-o", str(out / "signoff.tar.gz"), "--plain"]))
    for name, command in commands:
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
                  verdict="REQUIRES_EVIDENCE_REVIEW_NOT_A_TAPEOUT_PASS")
    (out / "result.json").write_text(json.dumps(record, indent=2) + "\n")
    print(out, flush=True)


if __name__ == "__main__":
    main()
