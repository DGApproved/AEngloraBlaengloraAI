#!/usr/bin/env bash
set -u
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
AITECH_ROOT="${AITECH_ROOT:-$(cd "$SCRIPT_DIR/../../.." && pwd)}"
AIDEV_ROOT="${AIDEV_ROOT:-$AITECH_ROOT/AIDev}"
MODELS_DIR="$AIDEV_ROOT/models"
GEN_DIR="$AITECH_ROOT/session.noq/dgapi/generated"
mkdir -p "$MODELS_DIR" "$GEN_DIR/images" "$GEN_DIR/videos" "$GEN_DIR/queue" "$GEN_DIR/logs"

pick_python() {
    for p in "$AITECH_ROOT/venv/bin/python" "$AITECH_ROOT/venv/bin/python3" python3 python; do
        if [[ "$p" == */* ]]; then [[ -x "$p" ]] && { echo "$p"; return; }
        else command -v "$p" >/dev/null 2>&1 && { command -v "$p"; return; }; fi
    done
    return 1
}
PY="$(pick_python)" || { echo '[Generator] Python runtime not found.'; exit 1; }
export AITECH_ROOT AIDEV_ROOT GENERATOR_MODELS_DIR="$MODELS_DIR" GENERATOR_OUTPUT_ROOT="$GEN_DIR"
exec "$PY" "$SCRIPT_DIR/generator_core.py" "$@"
