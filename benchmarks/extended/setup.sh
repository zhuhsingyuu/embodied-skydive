#!/usr/bin/env bash
# Isolated Python 3.10 runtime for LIBERO and the motion controls.
set -euo pipefail
umask 077
cd "$(dirname "$0")/../.."
root="$PWD/.deps/extended"
src="$root/source"
rev=8f1084e3132a39270c3a13ebe37270a43ece2a01
python_bin="${ARM_PYTHON:-python3.10}"
"$python_bin" -c 'import sys; assert sys.version_info[:2] == (3, 10)'
mkdir -p "$root"/{datasets,config}
if [[ ! -e "$src" ]]; then
    tmp=$(mktemp -d "$root/fetch.XXXXXX")
    git init --quiet "$tmp"
    git -C "$tmp" fetch --quiet --depth=1 https://github.com/Lifelong-Robot-Learning/LIBERO.git "$rev"
    git -C "$tmp" checkout --quiet --detach "$rev"
    mv "$tmp" "$src"
fi
test "$(git -C "$src" rev-parse HEAD)" = "$rev"
git -C "$src" diff --quiet HEAD --
if [[ -x .deps/uv ]]; then
    [[ -x "$root/sim/bin/python" ]] || .deps/uv venv --python "$python_bin" "$root/sim"
    installer=(.deps/uv pip install --python "$root/sim/bin/python")
else
    [[ -x "$root/sim/bin/python" ]] || "$python_bin" -m venv "$root/sim"
    installer=("$root/sim/bin/python" -m pip install)
fi
"${installer[@]}" --no-deps -r benchmarks/extended/requirements.lock
"$root/sim/bin/python" - "$root" <<'PY'
import sys
import yaml
from pathlib import Path
root=Path(sys.argv[1])
src=root/'source/libero/libero'
paths={'benchmark_root':src,'bddl_files':src/'bddl_files','init_states':src/'init_files','assets':src/'assets','datasets':root/'datasets'}
(root/'config/config.yaml').write_text(yaml.safe_dump({k:str(v) for k,v in paths.items()}))
PY
./benchmarks/extended/run.sh check
