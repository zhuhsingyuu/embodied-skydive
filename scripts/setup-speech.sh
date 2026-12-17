#!/usr/bin/env bash
# Optional recognizer for the streaming tabletop demo.
set -euo pipefail
cd "$(dirname "$0")/.."
umask 077
root="$PWD/.deps/live"
mkdir -p "$root"
python="$PWD/.venv/bin/python"
packages=(vosk==0.3.45 sounddevice==0.5.3)
if "$python" -m pip --version >/dev/null 2>&1; then
    "$python" -m pip install --disable-pip-version-check --target "$root/vosk" "${packages[@]}"
else
    .deps/uv pip install --python "$python" --target "$root/vosk" "${packages[@]}"
fi
name=vosk-model-small-cn-0.22
file="$root/chinese.zip"
if [[ ! -f "$file" ]]; then
    curl --fail --location --retry 2 --output "$file.part" "https://alphacephei.com/vosk/models/$name.zip"
    mv "$file.part" "$file"
fi
echo "3af8b0e7e0f835ae9d414ce5df580237a3cfb08d586c9fbbb0f7ff29ad5b14ba  $file" | sha256sum --check -
"$python" -m zipfile -e "$file" "$root"
PYTHONPATH="$root/vosk" "$python" -c 'from vosk import Model,SetLogLevel;import sys; SetLogLevel(-1);Model(sys.argv[1])' "$root/$name"
