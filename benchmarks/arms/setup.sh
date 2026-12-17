#!/usr/bin/env bash
# Python 3.10, headless rendering. Keep this environment separate from the agent.
set -euo pipefail
cd "$(dirname "$0")/../.."
umask 077
venv=.deps/arms
python_bin="${ARM_PYTHON:-python3.10}"
"$python_bin" -c 'import sys; assert sys.version_info[:2] == (3, 10), "Use ARM_PYTHON to select Python 3.10"'
mkdir -p .deps
flags=(--no-deps --only-binary=:all: -r benchmarks/arms/requirements.lock)
if [[ -x .deps/uv ]]; then
    [[ -x $venv/bin/python ]] || .deps/uv venv --python "$python_bin" "$venv"
    .deps/uv pip install --python "$venv/bin/python" "${flags[@]}"
else
    [[ -x $venv/bin/python ]] || "$python_bin" -m venv "$venv"
    "$venv/bin/python" -m pip install "${flags[@]}"
fi
PYTHONPATH="" "$venv/bin/python" -c 'import cv2, imageio_ffmpeg, robosuite, mujoco; print(robosuite.__version__, mujoco.__version__)'
