#!/usr/bin/env bash
# Source from a shell that runs the local ACT4/Sail toolchain.
ECOS_DEV_ROOT=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd)
export PATH="$ECOS_DEV_ROOT/build/act-tools/bin:$ECOS_DEV_ROOT/build/act-venv/bin:$ECOS_DEV_ROOT/build/mise-data/installs/ruby/3.4.13/bin:$ECOS_DEV_ROOT/build/ruby-gems/bin:$ECOS_DEV_ROOT/build/gcc15/bin:$ECOS_DEV_ROOT/build/sail/bin:$PATH"
export GEM_HOME="$ECOS_DEV_ROOT/build/ruby-gems"
export GEM_PATH="$GEM_HOME"
export BUNDLE_PATH="$ECOS_DEV_ROOT/build/act-bundle"
export BUNDLE_CACHE_PATH="$ECOS_DEV_ROOT/build/act-gem-cache"
export XDG_CACHE_HOME="$ECOS_DEV_ROOT/build/xdg-cache"
export XDG_DATA_HOME="$ECOS_DEV_ROOT/build/xdg-data"
export UV_CACHE_DIR="$ECOS_DEV_ROOT/build/uv-cache"
export UV_HTTP_TIMEOUT=30
