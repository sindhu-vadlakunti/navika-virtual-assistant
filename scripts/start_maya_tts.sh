#!/usr/bin/env bash
# Reuse the installed Maya environment and cached weights; no downloads or installs.
set -euo pipefail
repo="$1"
case "$repo" in '~/'*) repo="$HOME/${repo:2}" ;; esac
checkpoint="$2"
port="$3"
if [[ ! -f "$repo/maya3/server.py" || ! -x "$repo/.venv/bin/python" ]]; then
    echo "Maya installation missing at $repo; configure the Maya repository in NAVIKA settings." >&2
    exit 1
fi
cd "$repo"
export CC=/usr/bin/gcc CXX=/usr/bin/g++
export HF_HUB_OFFLINE=1 TRANSFORMERS_OFFLINE=1 PYTHONUNBUFFERED=1
# flock prevents duplicate GPU models when NAVIKA is restarted or opened twice.
exec flock -n "/tmp/navika-maya-${port}.lock" .venv/bin/python -m maya3.server \
    --ckpt "$checkpoint" --host 127.0.0.1 --port "$port" --max-seats 1 \
    < /dev/null
