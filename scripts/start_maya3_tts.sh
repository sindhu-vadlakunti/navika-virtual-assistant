#!/usr/bin/env bash
# Dedicated Maya 3 launcher. It does not modify or replace legacy TTS assets.
set -euo pipefail
repo="$1"
case "$repo" in '~/'*) repo="$HOME/${repo:2}" ;; esac
checkpoint="$2"
port="$3"

if [[ ! -f "$repo/maya3/server.py" || ! -x "$repo/.venv/bin/python" ]]; then
    echo "Maya 3 installation missing at $repo; configure the Maya 3 repository in NAVIKA settings." >&2
    exit 1
fi

cd "$repo"
export CC=/usr/bin/gcc CXX=/usr/bin/g++
export HF_HUB_OFFLINE=1 TRANSFORMERS_OFFLINE=1 PYTHONUNBUFFERED=1
exec flock -n "/tmp/navika-maya3-${port}.lock" \
    .venv/bin/python -m maya3.server \
    --ckpt "$checkpoint" \
    --host 127.0.0.1 \
    --port "$port" \
    --max-seats 1 \
    --max-pending 4 \
    --queue-deadline-ms 10000 \
    < /dev/null
