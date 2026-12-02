#!/usr/bin/env python3
import argparse
import hashlib
import json
from pathlib import Path
import subprocess
from build_manifest import validate

ROOT = Path(__file__).resolve().parents[3]
OUT = ROOT / "build/rv32_core"
results = []
parser=argparse.ArgumentParser(description='Run Spike differential tests on RTL or a mapped CPU.')
parser.add_argument('--profile',choices=['core','core_gate','core_rvfi'],default='core')
args=parser.parse_args()
profile=args.profile
logs=OUT if profile=='core' else OUT/profile
build = validate(profile)
for item in json.loads((OUT / "programs/manifest.json").read_text()):
    image = OUT / "programs" / item["image"]
    for waits in [0, 1]:
        seed = item["seed"] * 193
        run = subprocess.run([str(OUT / profile / "Vrv32_core"), str(image), str(seed), str(waits),
                              str(item['expected_trap']), str(int(item.get('continue_traps',False))),
                              str(int(item.get('irq_mode',False)))],
                             cwd=ROOT, text=True, capture_output=True, timeout=60)
        log = run.stdout + run.stderr
        (logs / f"test_{item['seed']}_{waits}.log").write_text(log)
        if run.returncode or "CORE_PASS" not in log:
            raise RuntimeError(log[-4000:])
        results.append({**item, "bus_seed": seed, "waits": waits, "pass": True,
                        "image_sha256": hashlib.sha256(image.read_bytes()).hexdigest(),
                        "result": log.strip()})
        print(log.strip(), flush=True)
assert validate(profile)==build
(logs / "results.json").write_text(json.dumps({
    "simulation_profile":profile,
    "build": build,
    "sources": build['sources'],
    "tests": results}, indent=2) + "\n")
