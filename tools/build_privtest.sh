#!/usr/bin/env bash
set -euo pipefail
project_root=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd)
cd "$project_root"
source tools/archtest_env.sh
test "$(git -C build/tools-src/riscv-arch-test rev-parse HEAD)" = ecaf47bdbbd0b68589e688b4e180f36169158798
git -C build/tools-src/riscv-arch-test diff --exit-code --quiet HEAD
mkdir -p build/arch-test-priv/tests
uv run --frozen --no-dev --project build/tools-src/riscv-arch-test testgen \
    build/tools-src/riscv-arch-test/testplans -o build/arch-test-priv/tests \
    --extensions Sm,Exceptions,InterruptsSm --jobs "${JOBS:-4}"
cp -a build/tools-src/riscv-arch-test/tests/env build/arch-test-priv/tests/
uv run --frozen --no-dev --project build/tools-src/riscv-arch-test act \
    ip/rv32_core/archtest/test_config.yaml --test-dir build/arch-test-priv/tests \
    --coverpoint-dir build/tools-src/riscv-arch-test/coverpoints \
    --workdir build/arch-test-priv --jobs "${JOBS:-4}"
python3 ip/rv32_core/archtest/privileged.py capture
