#!/usr/bin/env python3
import hashlib
import json
from pathlib import Path
import subprocess

ROOT = Path(__file__).resolve().parents[3]
OUT = ROOT / "build/rv32_core"
results = []
for item in json.loads((OUT / "programs/manifest.json").read_text()):
    image = OUT / "programs" / item["image"]
    for waits in [0, 1]:
        seed = item["seed"] * 193
        run = subprocess.run([str(OUT / "core/Vrv32_core"), str(image), str(seed), str(waits),
                              str(item['expected_trap']), str(int(item.get('continue_traps',False))),
                              str(int(item.get('irq_mode',False)))],
                             cwd=ROOT, text=True, capture_output=True, timeout=60)
        log = run.stdout + run.stderr
        (OUT / f"test_{item['seed']}_{waits}.log").write_text(log)
        if run.returncode or "CORE_PASS" not in log:
            raise RuntimeError(log[-4000:])
        results.append({**item, "bus_seed": seed, "waits": waits, "pass": True,
                        "image_sha256": hashlib.sha256(image.read_bytes()).hexdigest(),
                        "result": log.strip()})
        print(log.strip(), flush=True)
sources = sorted((ROOT / "ip/rv32_core/rtl").glob("*.sv"))
(OUT / "results.json").write_text(json.dumps({
    "sources": {str(p.relative_to(ROOT)): hashlib.sha256(p.read_bytes()).hexdigest() for p in sources},
    "tests": results}, indent=2) + "\n")
