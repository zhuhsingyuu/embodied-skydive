#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/../.."
umask 077
export PYTHONPATH="" MUJOCO_GL="${MUJOCO_GL:-egl}" MUJOCO_EGL_DEVICE_ID="${MUJOCO_EGL_DEVICE_ID:-0}"
export OPENBLAS_NUM_THREADS=1 NUMBA_CACHE_DIR="$PWD/.deps/arms-cache"
if [[ ! -x .deps/arms/bin/python ]]; then
    echo "Run ./benchmarks/arms/setup.sh first." >&2
    exit 1
fi
exec .deps/arms/bin/python benchmarks/arms/run.py "$@"
