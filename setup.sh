#!/usr/bin/env bash
# Reproducible on x86_64 Linux hosts. Never installs system packages.
set -euo pipefail
umask 077
cd "$(dirname "$0")"
mkdir -p .deps
download() {
    local src="$1" file="$2" hash="$3"
    if [[ ! -e "$file" ]]; then
        curl --fail --location --retry 2 "$src" -o "$file.part"
        echo "$hash  $file.part" | sha256sum -c -
        mv "$file.part" "$file"
    fi
    echo "$hash  $file" | sha256sum -c -
}
if [[ ! -x .venv/bin/python ]]; then
    python_bin="${PYTHON_BIN:-python3}"
    if [[ -x .deps/cpython/bin/python3 ]]; then
        python_bin="$PWD/.deps/cpython/bin/python3"
    elif [[ "${1:-}" == "--bootstrap" ]]; then
        download https://repo.anaconda.com/miniconda/Miniconda3-py312_25.1.1-2-Linux-x86_64.sh \
            .deps/miniconda.sh 4766d85b5f7d235ce250e998ebb5a8a8210cbd4f2b0fea4d2177b3ed9ea87884
        env -u PYTHONPATH bash .deps/miniconda.sh -b -p "$PWD/.deps/cpython"
        python_bin="$PWD/.deps/cpython/bin/python3"
    fi
    "$python_bin" -c 'import sys; assert sys.version_info[:2]==(3,12), "Set PYTHON_BIN to Python 3.12 or run ./setup.sh --bootstrap"'
    "$python_bin" -m venv .venv
fi
if .venv/bin/python -m pip --version >/dev/null 2>&1; then
    .venv/bin/python -m pip install --disable-pip-version-check --no-cache-dir --only-binary=:all: -r requirements.lock
else
    UV_CACHE_DIR="$PWD/.deps/cache" .deps/uv pip install --python .venv/bin/python --only-binary=:all: -r requirements.lock
fi
rev=24587d43faf23d546231d3b5f1cf4940358043d8
download "https://codeload.github.com/MiG-NJU/MiniSkydive/tar.gz/$rev" .deps/mini.tar.gz 166237d8826dbda4371afc8cc418cc8025e4d597f5e83d93305c45b30d2d3340
mkdir -p .deps/up
tar -xzf .deps/mini.tar.gz -C .deps/up --strip-components=1 --no-same-owner \
    "MiniSkydive-$rev/src" "MiniSkydive-$rev/LICENSE" "MiniSkydive-$rev/pyproject.toml"
