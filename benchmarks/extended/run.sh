#!/usr/bin/env bash
set -euo pipefail
umask 077
cd "$(dirname "$0")/../.."
root="${EXTENDED_ROOT:-$PWD/.deps/extended}"
export MUJOCO_GL="${MUJOCO_GL:-egl}" MUJOCO_EGL_DEVICE_ID="${MUJOCO_EGL_DEVICE_ID:-0}"
export OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 NUMBA_CACHE_DIR="$root/numba"
export LIBERO_CONFIG_PATH="$root/config" MPLCONFIGDIR="$root/mpl"
export PYTHONPATH="$root/source:$PWD/benchmarks/extended:$PWD/benchmarks/arms"
if [[ ! -f "$root/config/config.yaml" ]]; then
    echo "Run ./benchmarks/extended/setup.sh first" >&2
    exit 1
fi
case "${1:-}" in
    check) exec "$root/sim/bin/python" -c 'from libero_env import tasks,states; import retarget; assert sum(min(5,len(states(f))) for f in tasks()) == 200; print("40 tasks and 200 initial states ready")' ;;
    scenes) task=libero_env ;;
    replay) task=libero_eval ;;
    motion) task=retarget ;;
    *) echo "Choose check, scenes, replay or motion" >&2; exit 1 ;;
esac
shift
exec "$root/sim/bin/python" "benchmarks/extended/$task.py" "$@"
