#!/usr/bin/env bash
# =============================================================================
#  virtual-ai-drivers.sh  -  Three-backend local AI stack for LMDE 7 (Debian 13)
#
#    Text in/out   : llama.cpp  (llama-server)        -> http://127.0.0.1:8080
#    Image input   : vLLM       (OpenAI-compatible)   -> http://127.0.0.1:8000
#    Image output  : Stable Diffusion WebUI Forge API -> http://127.0.0.1:7860
#
#  Usage:
#    ./virtual-ai-drivers.sh       Install. Safe to re-run: finished parts are
#                              skipped, and parts that need a GPU are added or
#                              upgraded once the NVIDIA driver is working.
#    ./virtual-ai-drivers.sh -u    Uninstall everything this script installed.
#
#  Everything installed is recorded in ~/.tmp/.installlog, which is what -u
#  uses to undo the install. Only apt packages that were NOT already on the
#  system are recorded, so -u never removes software you had before.
# =============================================================================
set -euo pipefail

# ----------------------------------------------------------------- layout ---
# The whole stack lives in one folder. AutoKernel sets STACK_DIR to the
# "ai-stack" folder beside AutoKernel.sh; run on its own, it is ~/ai-stack.
STACK_DIR="${STACK_DIR:-$HOME/ai-stack}"
STACK_DIR="${STACK_DIR%/}"

# AutoKernel's Trash(DeleteMe) folder (set by AutoKernel). After 'AutoKernel -u'
# the previous stack sits in Trash(DeleteMe)/<date>/ai-stack, and an install can
# bring its backends and models back instead of downloading them again.
TRASH_DIR="${AK_TRASH_DIR:-}"

set_layout() {
    TEXT_MODELS="$STACK_DIR/models/text"      # your .gguf goes here
    VISION_MODELS="$STACK_DIR/models/vision"  # your vision model folder goes here
    IMAGE_MODELS="$STACK_DIR/models/image"    # your SD .safetensors goes here

    LLAMA_DIR="$STACK_DIR/backends/llama.cpp"
    VLLM_DIR="$STACK_DIR/backends/vllm"
    FORGE_DIR="$STACK_DIR/backends/forge"
    TOOLS_DIR="$STACK_DIR/tools"
    CACHE_DIR="$STACK_DIR/cache"
    BIN_DIR="$STACK_DIR/bin"

    # Keep every download cache inside the stack folder, so nothing is left
    # scattered around ~/.cache after an uninstall.
    export UV_CACHE_DIR="$CACHE_DIR/uv"
    export UV_PYTHON_INSTALL_DIR="$TOOLS_DIR/python"
    export PIP_CACHE_DIR="$CACHE_DIR/pip"
    export HF_HOME="$CACHE_DIR/huggingface"
    export XDG_CACHE_HOME="$CACHE_DIR/xdg"

    UV="$TOOLS_DIR/uv-venv/bin/uv"
}
set_layout

LOG_DIR="$HOME/.tmp"
LOG="$LOG_DIR/.installlog"

TEXT_PORT=8080
VISION_PORT=8000
IMAGE_PORT=7860


log()  { printf '\n\033[1;36m==> %s\033[0m\n' "$*"; }
info() { printf '    %s\n' "$*"; }
warn() { printf '\033[1;33m[!] %s\033[0m\n' "$*"; }
die()  { printf '\033[1;31m[x] %s\033[0m\n' "$*"; exit 1; }

usage() {
    cat <<EOF
Usage: $(basename "$0") [option]
  (none)   Install, or finish a previous install (e.g. after adding GPU drivers)
  -u       Uninstall everything this script installed (uses $LOG)
  -h       Show this help
EOF
}

# =========================================================== install log ===
# Line formats in the log:
#   TMPDIR <dir>      ~/.tmp was created by this script
#   APT <package>     apt package this script installed (incl. dependencies)
#   PATH <path>       file or folder this script created (deleted on -u)
#   MODELDIR <dir>    model folder (deleted on -u only if empty)
#   PARENT <dir>      container folder (deleted on -u only if empty)
#   DONE <part> <how> a finished component and how it was built
#   STACKDIR <dir>    where the stack was installed (latest line wins)

init_log() {
    local created=0
    if [[ ! -d $LOG_DIR ]]; then mkdir -p "$LOG_DIR"; created=1; fi
    if [[ ! -f $LOG ]]; then
        echo "# ai-stack install log - used by 'virtual-ai-drivers.sh -u'. Do not edit." > "$LOG"
    fi
    if [[ $created == 1 ]]; then record "TMPDIR $LOG_DIR"; fi
}

record()    { grep -qxF -- "$*" "$LOG" 2>/dev/null || echo "$*" >> "$LOG"; }
get_state() { awk -v c="$1" '$1=="DONE" && $2==c {s=$3} END {print s}' "$LOG"; }
set_state() { sed -i "/^DONE $1 /d" "$LOG"; echo "DONE $1 $2" >> "$LOG"; }

# Create folders (if missing) and record them under the given kind.
track_dir() {
    local kind=$1; shift
    local d
    for d in "$@"; do
        mkdir -p "$d"
        record "$kind $d"
    done
}

# ================================================================== apt ===
is_installed()   { dpkg-query -W -f='${Status}' "$1" 2>/dev/null | grep -q 'install ok installed'; }
installed_list() { dpkg-query -W -f='${db:Status-Abbrev} ${Package}\n' 2>/dev/null | awk '$1 ~ /^ii/ {print $2}' | sort -u; }

APT_UPDATED=0
# Installs only the packages that are missing, and logs every package that
# ends up newly installed (including automatic dependencies).
apt_install() {
    local missing=() p
    for p in "$@"; do is_installed "$p" || missing+=("$p"); done
    if (( ${#missing[@]} == 0 )); then
        info "Already installed: $*"
        return 0
    fi
    info "Installing: ${missing[*]}"
    local before after rc=0
    before=$(installed_list)
    if [[ $APT_UPDATED == 0 ]]; then sudo apt-get update; APT_UPDATED=1; fi
    sudo apt-get install -y "${missing[@]}" || rc=$?
    after=$(installed_list)
    while read -r p; do
        [[ -n $p ]] && record "APT $p"
    done < <(comm -13 <(echo "$before") <(echo "$after"))
    return $rc
}

# ============================================================= install ===
detect_gpu() {
    GPU="cpu"
    if command -v nvidia-smi >/dev/null 2>&1 && nvidia-smi >/dev/null 2>&1; then
        GPU="nvidia"
    fi
}

install_apt_packages() {
    log "System packages (apt)"
    apt_install git build-essential cmake pkg-config curl wget ca-certificates \
                python3 python3-venv python3-pip \
                libgl1 libglib2.0-0 google-perftools pciutils bc

    if [[ $GPU == "nvidia" ]]; then
        if ! apt_install nvidia-cuda-toolkit; then
            warn "nvidia-cuda-toolkit could not be installed (the non-free repository"
            warn "may be disabled). llama.cpp will stay on CPU until it is available."
        fi
    fi
}

install_uv() {
    log "uv (private Python versions for vLLM and Forge)"
    track_dir PATH "$TOOLS_DIR" "$CACHE_DIR"
    if [[ -x $UV ]] && ! "$UV" --version >/dev/null 2>&1; then
        warn "uv is broken; reinstalling it"
        rm -rf -- "$TOOLS_DIR/uv-venv"
    fi
    if [[ -x $UV ]]; then
        info "Already installed"
        return
    fi
    python3 -m venv "$TOOLS_DIR/uv-venv"
    "$TOOLS_DIR/uv-venv/bin/pip" install --quiet --upgrade pip uv
}

build_llama() {
    rm -rf "$LLAMA_DIR/build"
    cmake -S "$LLAMA_DIR" -B "$LLAMA_DIR/build" -DCMAKE_BUILD_TYPE=Release -DLLAMA_CURL=OFF "$@" &&
    cmake --build "$LLAMA_DIR/build" --config Release -j"$(nproc)" --target llama-server
}

install_llama() {
    log "Backend 1/3 (text): llama.cpp"
    local want="cpu" have
    if [[ $GPU == "nvidia" ]] && command -v nvcc >/dev/null 2>&1; then want="cuda"; fi
    have=$(get_state llama)

    if [[ $have == "cuda" || ( $have == "cpu" && $want == "cpu" ) ]]; then
        info "Already built ($have), skipping"
        return
    fi
    [[ $have == "cpu" ]] && info "CUDA is now available: rebuilding the CPU build with GPU support"

    record "PATH $LLAMA_DIR"
    if [[ ! -d $LLAMA_DIR/.git ]]; then
        rm -rf "$LLAMA_DIR"
        git clone --depth 1 https://github.com/ggml-org/llama.cpp "$LLAMA_DIR"
    fi

    if [[ $want == "cuda" ]]; then
        if build_llama -DGGML_CUDA=ON; then set_state llama cuda; return; fi
        warn "CUDA build failed; building for CPU instead"
    fi
    build_llama || die "llama.cpp build failed"
    set_state llama cpu
}

install_vllm() {
    log "Backend 2/3 (image input): vLLM"
    if [[ -n $(get_state vllm) ]]; then
        info "Already installed, skipping"
        return
    fi
    if [[ $GPU != "nvidia" ]]; then
        warn "No working NVIDIA GPU/driver detected, so vLLM was skipped."
        warn "Install the driver, reboot, and run this script again to add it."
        return
    fi
    record "PATH $VLLM_DIR"
    [[ -x $VLLM_DIR/venv/bin/python ]] || "$UV" venv --python 3.12 "$VLLM_DIR/venv"
    "$UV" pip install --python "$VLLM_DIR/venv/bin/python" vllm
    set_state vllm cuda
}

find_py310() {
    PY310=$(ls -d "$UV_PYTHON_INSTALL_DIR"/cpython-3.10*/bin/python3.10 2>/dev/null | head -n1 || true)
}

write_forge_config() {
    local args="--api --nowebui --port $IMAGE_PORT --ckpt-dir \"$IMAGE_MODELS\""
    [[ $GPU != "nvidia" ]] && args="$args --always-cpu --skip-torch-cuda-test"
    # Forge reads this on every start: Python 3.10, API-only, your model folder.
    cat > "$FORGE_DIR/webui-user.sh" <<EOF
#!/bin/bash
# Generated by virtual-ai-drivers.sh
python_cmd="$PY310"
export COMMANDLINE_ARGS='$args'
export PIP_CACHE_DIR="$PIP_CACHE_DIR"
export HF_HOME="$HF_HOME"
export XDG_CACHE_HOME="$XDG_CACHE_HOME"
EOF
}

install_forge() {
    log "Backend 3/3 (image output): Stable Diffusion WebUI Forge"
    local have
    have=$(get_state forge)

    if [[ $have == "nvidia" || ( $have == "cpu" && $GPU == "cpu" ) ]]; then
        info "Already installed ($have), skipping"
        return
    fi

    find_py310
    if [[ $have == "cpu" ]]; then
        # PyTorch from the first install already supports CUDA; only the
        # CPU-only launch flags need to go.
        info "GPU now available: switching Forge from CPU to GPU mode"
        write_forge_config
        set_state forge nvidia
        return
    fi

    record "PATH $FORGE_DIR"
    if [[ ! -d $FORGE_DIR/.git ]]; then
        rm -rf "$FORGE_DIR"
        git clone https://github.com/lllyasviel/stable-diffusion-webui-forge "$FORGE_DIR"
    fi
    if [[ -z $PY310 ]]; then "$UV" python install 3.10; find_py310; fi
    [[ -n $PY310 ]] || die "Could not set up Python 3.10 for Forge"

    write_forge_config
    [[ $GPU != "nvidia" ]] && warn "Forge will run on CPU for now. Each image will be slow."
    info "First-time setup downloads PyTorch (several GB)"
    ( cd "$FORGE_DIR" && ./webui.sh --exit ) || die "Forge first-time setup failed"
    set_state forge "$GPU"
}

write_launchers() {
    log "Launcher scripts"
    track_dir PATH "$BIN_DIR"

    local cache_env
    cache_env="export HF_HOME=\"$HF_HOME\" XDG_CACHE_HOME=\"$XDG_CACHE_HOME\""

    cat > "$BIN_DIR/start-text.sh" <<EOF
#!/usr/bin/env bash
# Starts llama.cpp on port $TEXT_PORT. Optional argument: path to a .gguf file.
MODEL="\${1:-\$(find "$TEXT_MODELS" -maxdepth 1 -iname '*.gguf' ! -iname '*mmproj*' | sort | head -n1)}"
if [[ -z "\$MODEL" ]]; then echo "No .gguf file found in $TEXT_MODELS"; exit 1; fi
echo "Loading \$MODEL"
exec "$LLAMA_DIR/build/bin/llama-server" -m "\$MODEL" \\
    --host 127.0.0.1 --port $TEXT_PORT -c \${CTX:-8192} -ngl \${GPU_LAYERS:-999}
EOF

    cat > "$BIN_DIR/start-vision.sh" <<EOF
#!/usr/bin/env bash
# Starts vLLM on port $VISION_PORT. Optional argument: path to a model folder.
if [[ ! -x "$VLLM_DIR/venv/bin/vllm" ]]; then
    echo "vLLM is not installed yet. Install the NVIDIA driver, then re-run virtual-ai-drivers.sh."; exit 1
fi
if ! "$VLLM_DIR/venv/bin/python" -c 'import vllm' >/dev/null 2>&1; then
    echo "vLLM's Python environment is broken (it was moved, or its Python is missing)."
    echo "Re-run virtual-ai-drivers.sh (AutoKernel option 23, Tier 6) to repair it."; exit 1
fi
$cache_env VLLM_CACHE_ROOT="$CACHE_DIR/vllm" TRITON_CACHE_DIR="$CACHE_DIR/triton"
MODEL="\${1:-\$(find "$VISION_MODELS" -mindepth 2 -maxdepth 2 -name config.json -printf '%h\n' | sort | head -n1)}"
if [[ -z "\$MODEL" ]]; then echo "No model folder (with config.json) found in $VISION_MODELS"; exit 1; fi
echo "Loading \$MODEL"
# vLLM normally claims 90% of VRAM. 0.45 leaves room for the other two backends.
exec "$VLLM_DIR/venv/bin/vllm" serve "\$MODEL" \\
    --host 127.0.0.1 --port $VISION_PORT \\
    --max-model-len \${CTX:-8192} --gpu-memory-utilization \${VLLM_GPU_MEM:-0.45}
EOF

    cat > "$BIN_DIR/start-image.sh" <<EOF
#!/usr/bin/env bash
# Starts Forge's API on port $IMAGE_PORT (settings live in webui-user.sh).
# Optional argument: path to a .safetensors checkpoint to load at start-up.
cd "$FORGE_DIR" && exec ./webui.sh \${1:+--ckpt "\$1"}
EOF
    chmod +x "$BIN_DIR"/start-*.sh

    record "PATH $STACK_DIR/stack.env"
    cat > "$STACK_DIR/stack.env" <<EOF
TEXT_URL=http://127.0.0.1:$TEXT_PORT
VISION_URL=http://127.0.0.1:$VISION_PORT
IMAGE_URL=http://127.0.0.1:$IMAGE_PORT
TEXT_MODELS=$TEXT_MODELS
VISION_MODELS=$VISION_MODELS
IMAGE_MODELS=$IMAGE_MODELS
BIN_DIR=$BIN_DIR
EOF
}

status_of() {
    local s
    s=$(get_state "$1")
    if [[ -n $s ]]; then echo "installed ($s)"; else echo "NOT installed yet (needs NVIDIA driver)"; fi
}

print_summary() {
    cat <<EOF

=============================================================================
 Status
   Text         llama.cpp : $(status_of llama)
   Image input  vLLM      : $(status_of vllm)
   Image output Forge     : $(status_of forge)

 Put your model files in these folders:

 1. TEXT (GGUF file):
    $TEXT_MODELS/

 2. IMAGE INPUT (vision model, safetensors):
    $VISION_MODELS/<model-name>/
      Copy the WHOLE model folder, including config.json, the tokenizer
      files and preprocessor_config.json, not just the .safetensors files.

 3. IMAGE OUTPUT (Stable Diffusion checkpoint, safetensors):
    $IMAGE_MODELS/

 Start each backend in its own terminal:
    $BIN_DIR/start-text.sh     -> http://127.0.0.1:$TEXT_PORT
    $BIN_DIR/start-vision.sh   -> http://127.0.0.1:$VISION_PORT
    $BIN_DIR/start-image.sh    -> http://127.0.0.1:$IMAGE_PORT

 Install log: $LOG   (uninstall with: $(basename "$0") -u)
=============================================================================
EOF
}

# Where an earlier run installed the stack, if anywhere.
# Logs from before STACKDIR was recorded name the stack root as the first PARENT.
logged_stack_dir() {
    local d
    d=$(sed -n 's/^STACKDIR //p' "$LOG" 2>/dev/null | tail -n1)
    [[ -n $d ]] || d=$(sed -n 's/^PARENT //p' "$LOG" 2>/dev/null | head -n1)
    printf '%s\n' "$d"
}

# If the stack was installed somewhere else before (e.g. ~/ai-stack before
# AutoKernel started placing it beside itself), offer to move it or keep it.
resolve_stack_dir() {
    local old answer
    old=$(logged_stack_dir)
    if [[ -n $old && $old != "$STACK_DIR" && -d $old ]]; then
        warn "The AI stack is already installed at: $old"
        info "This run would place it at:            $STACK_DIR"
        info "  m) Move it there (your models move too; the Python environments"
        info "     are rebuilt, since they can't be moved, about a 15-20 GB download)"
        info "  k) Keep using $old"
        read -r -p "    Choice [M/k]: " answer || true
        if [[ $answer =~ ^[Kk] ]]; then
            STACK_DIR=$old
            set_layout
            info "Keeping $old"
        else
            if [[ -e $STACK_DIR ]] && [[ -n $(ls -A "$STACK_DIR" 2>/dev/null) ]]; then
                die "$STACK_DIR already exists and isn't empty. Move or remove it, then re-run."
            fi
            rmdir "$STACK_DIR" 2>/dev/null || true
            mkdir -p "$(dirname "$STACK_DIR")"
            log "Moving $old to $STACK_DIR"
            mv -- "$old" "$STACK_DIR"
            # Repoint the log's recorded paths at the new location.
            awk -v o="$old" -v n="$STACK_DIR" '
                ($1=="PATH" || $1=="PARENT" || $1=="MODELDIR") {
                    p = substr($0, length($1) + 2)
                    if (p == o || index(p, o "/") == 1) { print $1 " " n substr(p, length(o) + 1); next }
                }
                { print }' "$LOG" > "$LOG.tmp" && mv "$LOG.tmp" "$LOG"
            # Python virtual environments store absolute paths; rebuild them.
            rm -rf -- "$VLLM_DIR/venv" "$FORGE_DIR/venv" "$TOOLS_DIR/uv-venv"
            sed -i -e '/^DONE vllm /d' -e '/^DONE forge /d' "$LOG"
        fi
    fi
    sed -i '/^STACKDIR /d' "$LOG"
    echo "STACKDIR $STACK_DIR" >> "$LOG"
}

# --------------------------------------------------- import from trash ---
# Size of a path, for display.
size_of() { du -sh -- "$1" 2>/dev/null | cut -f1; }

# The pieces of a stack that can be brought back, relative to the stack root.
# Models are listed one by one so models already in place are never overwritten.
importable_items() {
    local src=$1 d m
    for d in backends/llama.cpp backends/vllm backends/forge tools cache; do
        [[ -e $src/$d ]] && printf '%s\n' "$d"
    done
    for d in models/text models/vision models/image; do
        for m in "$src/$d"/* "$src/$d"/.[!.]*; do
            [[ -e $m ]] && printf '%s\n' "$d/${m##*/}"
        done
    done
}

import_from_trash() {
    [[ -n $TRASH_DIR && -d $TRASH_DIR ]] || return 0
    local cands=() c i pick answer item plan=() orig mode src

    # Newest first: the trash subfolders are named by date and time.
    while IFS= read -r c; do
        [[ -n $(importable_items "$c") ]] && cands+=("$c")
    done < <(find "$TRASH_DIR" -mindepth 2 -maxdepth 2 -type d -name ai-stack 2>/dev/null | sort -r)
    (( ${#cands[@]} )) || return 0

    log "Previous AI stack found in $(basename "$TRASH_DIR")"
    for i in "${!cands[@]}"; do
        c=${cands[$i]}
        info "$((i + 1))) $(basename "$(dirname "$c")")   ($(size_of "$c"))"
        for item in backends/llama.cpp backends/vllm backends/forge; do
            [[ -e $c/$item ]] && info "      ${item#backends/}: $(size_of "$c/$item")"
        done
        local n
        n=$(importable_items "$c" | grep -c '^models/' || true)
        info "      models: $n"
    done
    read -r -p "    Import from which one? [1-${#cands[@]}, default 1, n = none] " answer || true
    [[ $answer =~ ^[Nn] ]] && { info "Not importing"; return 0; }
    pick=1
    if [[ $answer =~ ^[0-9]+$ ]] && (( answer >= 1 && answer <= ${#cands[@]} )); then pick=$answer; fi
    src=${cands[$((pick - 1))]}

    # Only bring back what the current stack doesn't already have.
    while IFS= read -r item; do
        [[ -e $STACK_DIR/$item ]] || plan+=("$item")
    done < <(importable_items "$src")
    if (( ${#plan[@]} == 0 )); then
        info "The current stack already has everything that's in that copy."
        return 0
    fi
    info "Can import (not present in $STACK_DIR yet):"
    for item in "${plan[@]}"; do info "    $item  ($(size_of "$src/$item"))"; done
    info "  m) Move them out of the trash (instant, same drive)"
    info "  c) Copy them (keeps the trash copy intact, uses extra space)"
    info "  n) Don't import"
    read -r -p "    Choice [M/c/n]: " mode || true
    [[ $mode =~ ^[Nn] ]] && { info "Not importing"; return 0; }

    for item in "${plan[@]}"; do
        mkdir -p "$STACK_DIR/$(dirname "$item")"
        if [[ $mode =~ ^[Cc] ]]; then
            cp -a -- "$src/$item" "$STACK_DIR/$item"
        else
            mv -- "$src/$item" "$STACK_DIR/$item"
        fi
        info "Imported $item"
    done

    # Python environments only work at the path they were created at. The trash
    # README names the folder the stack was moved out of; if that wasn't this
    # stack's location, rebuild the environments (the rest is reused).
    orig=$(sed -n "s/^Moved by 'AutoKernel -u' on .* from: //p" "$(dirname "$src")/README.txt" 2>/dev/null | head -n1)
    if [[ -z $orig || "$orig/ai-stack" != "$STACK_DIR" ]]; then
        info "Imported to a different location than it came from: Python environments will be rebuilt."
        rm -rf -- "$VLLM_DIR/venv" "$FORGE_DIR/venv" "$TOOLS_DIR/uv-venv"
    fi
}

# Makes the log match what is actually on disk: components whose files are
# gone (e.g. moved to the trash) are marked not installed, and components that
# are present but unlogged (e.g. just imported) are adopted.
# A Python environment is usable only if its interpreter actually runs and the
# package is importable. A moved or half-copied environment still has its files
# (so "-x" passes) but its interpreter path points somewhere that no longer exists.
venv_ok() {
    local venv=$1 pkg=$2
    "$venv/bin/python" -c "import importlib.util, sys; sys.exit(importlib.util.find_spec('$pkg') is None)" \
        >/dev/null 2>&1
}

reconcile_states() {
    local state
    # llama.cpp
    state=$(get_state llama)
    if [[ -x $LLAMA_DIR/build/bin/llama-server ]]; then
        if [[ -z $state ]]; then
            if grep -q '^GGML_CUDA:BOOL=ON' "$LLAMA_DIR/build/CMakeCache.txt" 2>/dev/null; then state=cuda; else state=cpu; fi
            record "PATH $LLAMA_DIR"; set_state llama "$state"
            info "Reusing llama.cpp ($state build)"
        fi
    elif [[ -n $state ]]; then
        sed -i '/^DONE llama /d' "$LOG"
    fi
    # vLLM
    state=$(get_state vllm)
    if [[ -e $VLLM_DIR/venv ]] && ! venv_ok "$VLLM_DIR/venv" vllm; then
        warn "vLLM's Python environment is broken (moved, or its Python is missing); rebuilding it"
        rm -rf -- "$VLLM_DIR/venv"
    fi
    if [[ -x $VLLM_DIR/venv/bin/vllm ]]; then
        if [[ -z $state ]]; then record "PATH $VLLM_DIR"; set_state vllm cuda; info "Reusing vLLM"; fi
    elif [[ -n $state ]]; then
        sed -i '/^DONE vllm /d' "$LOG"
    fi
    # Forge
    state=$(get_state forge)
    if [[ -e $FORGE_DIR/venv ]] && ! venv_ok "$FORGE_DIR/venv" torch; then
        warn "Forge's Python environment is broken (moved, or its Python is missing); rebuilding it"
        rm -rf -- "$FORGE_DIR/venv"
    fi
    if [[ -d $FORGE_DIR/.git && -x $FORGE_DIR/venv/bin/python ]]; then
        if [[ -z $state ]]; then
            if grep -q -- '--always-cpu' "$FORGE_DIR/webui-user.sh" 2>/dev/null; then state=cpu; else state=nvidia; fi
            record "PATH $FORGE_DIR"; set_state forge "$state"
            info "Reusing Forge ($state mode)"
        fi
    elif [[ -n $state ]]; then
        sed -i '/^DONE forge /d' "$LOG"
        # A Forge source checkout without its environment is finished by install_forge.
        [[ -d $FORGE_DIR/.git ]] && record "PATH $FORGE_DIR"
    fi
    [[ -d $TOOLS_DIR ]] && record "PATH $TOOLS_DIR"
    [[ -d $CACHE_DIR ]] && record "PATH $CACHE_DIR"
    return 0
}

do_install() {
    init_log
    resolve_stack_dir
    import_from_trash
    reconcile_states
    detect_gpu
    log "Detected GPU: $GPU"

    # Folders: the stack root and containers are removed on -u only if empty,
    # and model folders are never deleted while they still hold your files.
    track_dir PARENT "$STACK_DIR" "$STACK_DIR/backends" "$STACK_DIR/models"
    track_dir MODELDIR "$TEXT_MODELS" "$VISION_MODELS" "$IMAGE_MODELS"

    install_apt_packages
    install_uv
    install_llama
    install_vllm
    install_forge
    write_launchers
    print_summary
}

# =========================================================== uninstall ===
# Deletes only inside your home folder or the folder the stack was installed in.
safe_rm() {
    local p=$1 d
    if [[ $p != *..* ]]; then
        if [[ $p == "$HOME"/?* ]]; then rm -rf -- "$p"; return; fi
        while read -r d; do
            [[ ${#d} -gt 1 && ( $p == "$d" || $p == "$d"/?* ) ]] && { rm -rf -- "$p"; return; }
        done < <(sed -n 's/^STACKDIR //p' "$LOG"; logged_stack_dir)
    fi
    warn "Refusing to delete $p (outside your home folder and the stack folder)"
}

do_uninstall() {
    [[ -f $LOG ]] || { echo "No install log at $LOG - nothing to uninstall."; exit 0; }

    local installed_at
    installed_at=$(logged_stack_dir)
    if [[ -n $installed_at && $installed_at != "$STACK_DIR" ]]; then
        STACK_DIR=$installed_at
        set_layout
    fi
    if pgrep -f -- "$STACK_DIR/backends" >/dev/null 2>&1; then
        die "A backend is still running. Stop it (Ctrl+C in its terminal) and try again."
    fi

    local paths=() modeldirs=() parents=() pkgs=() p
    mapfile -t paths     < <(sed -n 's/^PATH //p'     "$LOG" | tac)
    mapfile -t modeldirs < <(sed -n 's/^MODELDIR //p' "$LOG")
    mapfile -t parents   < <(sed -n 's/^PARENT //p'   "$LOG" | tac)
    while read -r p; do
        [[ -n $p ]] && is_installed "$p" && pkgs+=("$p")
    done < <(sed -n 's/^APT //p' "$LOG")

    echo "This will remove:"
    for p in "${paths[@]}"; do echo "    $p"; done
    echo "    ${#pkgs[@]} apt package(s) that this script installed"
    echo "Model folders are only removed if they are empty; your model files are kept."
    read -r -p "Proceed? [y/N] " answer
    [[ $answer =~ ^[Yy]$ ]] || { echo "Cancelled."; exit 0; }

    log "Removing installed files"
    for p in "${paths[@]}"; do
        [[ -e $p ]] && { info "$p"; safe_rm "$p"; }
    done

    local kept=()
    for p in "${modeldirs[@]}"; do
        [[ -d $p ]] || continue
        rmdir "$p" 2>/dev/null || kept+=("$p")
    done
    for p in "${parents[@]}"; do
        [[ -d $p ]] && rmdir "$p" 2>/dev/null || true
    done

    if (( ${#pkgs[@]} > 0 )); then
        log "Removing apt packages"
        # Mark them as automatically installed, then remove only those that
        # nothing else on the system depends on.
        sudo apt-mark auto "${pkgs[@]}" >/dev/null
        local removable=() still_needed=()
        mapfile -t removable < <(comm -12 \
            <(printf '%s\n' "${pkgs[@]}" | sort -u) \
            <(apt-get -s autoremove 2>/dev/null | awk '/^Remv /{sub(/:.*/,"",$2); print $2}' | sort -u))
        if (( ${#removable[@]} > 0 )); then
            sudo apt-get purge -y "${removable[@]}"
        fi
        mapfile -t still_needed < <(comm -23 \
            <(printf '%s\n' "${pkgs[@]}" | sort -u) \
            <(printf '%s\n' "${removable[@]}" | sort -u))
        if (( ${#still_needed[@]} > 0 )) && [[ -n ${still_needed[0]} ]]; then
            warn "Kept because other software now depends on them: ${still_needed[*]}"
        fi
    fi

    local tmpdir_created=0
    grep -q '^TMPDIR ' "$LOG" && tmpdir_created=1
    rm -f -- "$LOG"
    [[ $tmpdir_created == 1 ]] && rmdir "$LOG_DIR" 2>/dev/null || true

    log "Uninstall complete"
    if (( ${#kept[@]} > 0 )); then
        warn "These model folders still contain files and were kept:"
        for p in "${kept[@]}"; do info "$p"; done
    fi
}

# ================================================================ main ===
[[ $EUID -ne 0 ]] || die "Run this as your normal user, not root. It asks for sudo when needed."

case "${1:-}" in
    "")              do_install ;;
    -u|--uninstall)  do_uninstall ;;
    -h|--help)       usage ;;
    *)               usage; exit 1 ;;
esac
