#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")"
umask 077
export PYTHONPATH="$PWD/.deps/up/src:$PWD"
export MUJOCO_GL="${MUJOCO_GL:-egl}" MESA_SHADER_CACHE_DISABLE=true OPENBLAS_NUM_THREADS=1 LP_NUM_THREADS=1
if [[ ! -x .venv/bin/python || ! -d .deps/up/src/skydive_agent ]]; then
    echo 'Run ./setup.sh first. See README.md.' >&2
    exit 1
fi
if [[ "${1:-}" == "resident" ]]; then
    shift
    export NUMBA_CACHE_DIR="$PWD/.deps/arms-cache"
    exec .venv/bin/python -m embodied.resident "$@"
fi
if [[ "${1:-}" == "panda" ]]; then
    shift
    export PYTHONPATH="$PYTHONPATH:$PWD/.deps/live/vosk"
    export NUMBA_CACHE_DIR="$PWD/.deps/arms-cache"
    exec .venv/bin/python -m embodied.panda "$@"
fi
if [[ "${1:-}" == "stream" ]]; then
    shift
    export PYTHONPATH="$PYTHONPATH:$PWD/.deps/live/vosk"
    exec .venv/bin/python -m embodied.stream "$@"
fi
if [[ "${1:-}" == "sort" ]]; then
    shift
    exec .venv/bin/python -m embodied.sorting "$@"
fi
if [[ "${1:-}" == "vision" ]]; then
    shift
    exec .venv/bin/python scripts/vision_matrix.py "$@"
fi
if [[ "${1:-}" == "refusal" ]]; then
    shift
    exec .venv/bin/python scripts/refusal.py "$@"
fi
if [[ "${1:-}" == "probe" ]]; then
    shift
    exec .venv/bin/python scripts/recall_probe.py "$@"
fi
if [[ "${1:-}" == "budget" ]]; then
    exec .venv/bin/python -m embodied.budget
fi
if [[ "${1:-}" == "paired" ]]; then
    shift
    exec .venv/bin/python scripts/paired.py "$@"
fi
if [[ "${1:-}" == "test" ]]; then
    shift
    exec .venv/bin/python -m pytest -q tests "$@"
fi
exec .venv/bin/python -m embodied "$@"
