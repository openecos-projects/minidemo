#!/usr/bin/env bash
set -euo pipefail
project_root=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd)
spike_revision=7df94dc089650d157b48cfb2f6bf935166fc6124
cd "$project_root"
mkdir -p build/tools-src build/tools-debs build/tool-deps build/spike-build build/tools
if [[ ! -d build/tools-src/spike/.git ]]; then
    git clone https://github.com/riscv-software-src/riscv-isa-sim.git build/tools-src/spike
fi
git -C build/tools-src/spike checkout --detach "$spike_revision"
git -C build/tools-src/spike submodule update --init --recursive
cd build/tools-debs
apt-get download device-tree-compiler=1.6.1-1 \
    libboost1.74-dev=1.74.0-14ubuntu3 libboost-system1.74-dev=1.74.0-14ubuntu3 \
    libboost-system1.74.0=1.74.0-14ubuntu3 libboost-regex1.74-dev=1.74.0-14ubuntu3 \
    libboost-regex1.74.0=1.74.0-14ubuntu3
for package in ./*.deb; do dpkg-deb -x "$package" ../tool-deps; done
cd ../spike-build
PATH="$project_root/build/tool-deps/usr/bin:$PATH" ../tools-src/spike/configure \
    --prefix="$project_root/build/tools" \
    --with-boost="$project_root/build/tool-deps/usr" \
    --with-boost-libdir="$project_root/build/tool-deps/usr/lib/x86_64-linux-gnu" > configure.log 2>&1
# Boost 1.74 concept checks trigger GCC 11's nonnull diagnostic; retain all other -Werror checks.
make -j"${JOBS:-4}" CXXFLAGS=-Wno-error=nonnull > build.log 2>&1
./spike --help > version.txt 2>&1
head -n 3 version.txt
