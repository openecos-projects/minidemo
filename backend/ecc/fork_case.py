#!/usr/bin/env python3
"""Fork an ECC checkpoint and record a parameter experiment without replacing it."""
import argparse
import hashlib
import json
from pathlib import Path
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[2]


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("project", type=Path)
    p.add_argument("name")
    p.add_argument("--source-workspace", default="full")
    p.add_argument("--from-step", required=True)
    p.add_argument("--set", action="append", default=[])
    p.add_argument("--parameter-step", help="ECC step scope for parameters that require --step")
    p.add_argument("--cpus", required=True)
    p.add_argument("--ecc", type=Path, default=ROOT / ".local/ecc_campaign/bin/ecc")
    args = p.parse_args()
    project, ecc = args.project.resolve(), args.ecc.resolve()
    out = project / "experiments" / args.name
    out.mkdir(parents=True, exist_ok=False)
    commands = [[str(ecc), "workspace", "fork", args.source_workspace, args.name,
                 "--from", args.from_step, "--project", str(project), "--plain"]]
    if args.set:
        commands.append([str(ecc), "param", "apply", "--project", str(project),
                         "--workspace", args.name, "--plain",
                         *(["--step", args.parameter_step] if args.parameter_step else []),
                         *[word for v in args.set for word in ["--set", v]]])
    record = []
    for i, command in enumerate(commands):
        print(" ".join(command[1:]), flush=True)
        log = out / f"{i}.log"
        with log.open("w") as f:
            result = subprocess.run(command, stdout=f, stderr=subprocess.STDOUT)
        record.append({"argv": command, "exit_code": result.returncode,
                       "log_sha256": hashlib.sha256(log.read_bytes()).hexdigest()})
        (out / "commands.json").write_text(json.dumps(record, indent=2) + "\n")
        if result.returncode:
            raise SystemExit(result.returncode)
    command = [sys.executable, "-u", str(ROOT / "backend/ecc/run_case.py"), str(project),
               "--workspace", args.name, "--resume", "--cpus", args.cpus, "--ecc", str(ecc)]
    raise SystemExit(subprocess.call(command))


if __name__ == "__main__":
    main()
