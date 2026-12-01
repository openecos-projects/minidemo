#!/usr/bin/env bash
set -euo pipefail
project_root=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd)
cd "$project_root"
source tools/archtest_env.sh
test "$(git -C build/tools-src/riscv-arch-test rev-parse HEAD)" = ecaf47bdbbd0b68589e688b4e180f36169158798
uv run --no-dev --project build/tools-src/riscv-arch-test act \
    ip/rv32_core/archtest/test_config.yaml \
    --test-dir build/tools-src/riscv-arch-test/tests \
    --coverpoint-dir build/tools-src/riscv-arch-test/coverpoints \
    --workdir build/arch-test --extensions I,M,Zca,Zicsr,Zifencei --jobs "${JOBS:-4}"
