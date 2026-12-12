#!/usr/bin/env bash
##########################################################################################
# Liscense for Specific Graduated source files: Apachev2.0... enables wider use cases    #
#   Copyright <2026> <DGApproved>                                                        #
#                                                                                        #
#   Licensed under the Apache License, Version 2.0 (the "License");                      #
#   you may not use this file except in compliance with the License.                     #
#   You may obtain a copy of the License at                                              #
#                                                                                        #
#       http://www.apache.org/licenses/LICENSE-2.0                                       #
#                                                                                        #
#   Unless required by applicable law or agreed to in writing, software                  #
#   distributed under the License is distributed on an "AS IS" BASIS,                    #
#   WITHOUT WARRANTIES OR CONDITIONS OF ANY KIND, either express or implied.             #
#   See the License for the specific language governing permissions and                  #
#   limitations under the License.                                                       #
##########################################################################################
set -u
SELF="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)/$(basename "${BASH_SOURCE[0]}")"
AITECH_ROOT="$(cd "$(dirname "$SELF")/../../.." && pwd)"
THIRDPARTY="$AITECH_ROOT/AIDev/Install"
mkdir -p "$THIRDPARTY"

# Record shape (custom entries may be added):
# ProgramName=
# install=n
# installed=f
# arguments=
# detect=command-or-path
# command=install/build command
# V32_INSTALLER_RUNTIME
# --scan refreshes installed=t/f while preserving install errors until explicitly cleared.
# --install executes ONLY install=y records.
# --ensure NAME... is reserved for an explicit STAN dependency-install approval.
# Failed attempts become installed=error;<code>; --clear-errors resets them to f for retry.

# The manifest is data, not executable shell. The no-op heredoc keeps the exact
# NAME=/install=/installed=/arguments= syntax user-editable and parser-readable.
: <<'AITECH_INSTALL_MANIFEST'
### UNIX ###
FFmpeg=
install=n
installed=f
arguments=
detect=ffmpeg
command=command -v brew >/dev/null 2>&1 && brew install ffmpeg

ComfyUI=
install=n
installed=f
arguments=--listen 127.0.0.1 --port 8188
detect=$THIRDPARTY/ComfyUI/main.py
command=git clone https://github.com/Comfy-Org/ComfyUI.git "$THIRDPARTY/ComfyUI" && python3 -m pip install -r "$THIRDPARTY/ComfyUI/requirements.txt"

AUTOMATIC1111=
install=n
installed=f
arguments=--api --listen --port 7860
detect=$THIRDPARTY/stable-diffusion-webui/webui.sh
command=git clone https://github.com/AUTOMATIC1111/stable-diffusion-webui.git "$THIRDPARTY/stable-diffusion-webui"

WhisperCpp=
install=n
installed=f
arguments=
detect=$THIRDPARTY/whisper.cpp/build/bin/whisper-cli
command=git clone https://github.com/ggml-org/whisper.cpp.git "$THIRDPARTY/whisper.cpp" && cmake -S "$THIRDPARTY/whisper.cpp" -B "$THIRDPARTY/whisper.cpp/build" && cmake --build "$THIRDPARTY/whisper.cpp/build" -j

Piper=
install=n
installed=f
arguments=
detect=piper
command=python3 -m pip install piper-tts

StableAudioTools=
install=n
installed=f
arguments=
detect=python:stable_audio_tools
command=python3 -m pip install stable-audio-tools

AudioCraft=
install=n
installed=f
arguments=
detect=python:audiocraft
command=python3 -m pip install -U audiocraft

### LINUX ###
FFmpeg=
install=n
installed=f
arguments=
detect=ffmpeg
command=sudo apt-get update && sudo apt-get install -y ffmpeg

ComfyUI=
install=n
installed=f
arguments=--listen 127.0.0.1 --port 8188
detect=$THIRDPARTY/ComfyUI/main.py
command=git clone https://github.com/Comfy-Org/ComfyUI.git "$THIRDPARTY/ComfyUI" && python3 -m pip install -r "$THIRDPARTY/ComfyUI/requirements.txt"

AUTOMATIC1111=
install=n
installed=f
arguments=--api --listen --port 7860
detect=$THIRDPARTY/stable-diffusion-webui/webui.sh
command=git clone https://github.com/AUTOMATIC1111/stable-diffusion-webui.git "$THIRDPARTY/stable-diffusion-webui"

WhisperCpp=
install=n
installed=f
arguments=
detect=$THIRDPARTY/whisper.cpp/build/bin/whisper-cli
command=sudo apt-get update && sudo apt-get install -y git cmake build-essential && git clone https://github.com/ggml-org/whisper.cpp.git "$THIRDPARTY/whisper.cpp" && cmake -S "$THIRDPARTY/whisper.cpp" -B "$THIRDPARTY/whisper.cpp/build" && cmake --build "$THIRDPARTY/whisper.cpp/build" -j

Piper=
install=n
installed=f
arguments=
detect=piper
command=python3 -m pip install piper-tts

StableAudioTools=
install=n
installed=f
arguments=
detect=python:stable_audio_tools
command=python3 -m pip install stable-audio-tools

AudioCraft=
install=n
installed=f
arguments=
detect=python:audiocraft
command=python3 -m pip install -U audiocraft

### NT ###
FFmpeg=
install=n
installed=f
arguments=
detect=ffmpeg.exe
command=powershell.exe -NoProfile -Command "winget install --id Gyan.FFmpeg -e"

ComfyUI=
install=n
installed=f
arguments=--listen 127.0.0.1 --port 8188
detect=$THIRDPARTY/ComfyUI/main.py
command=powershell.exe -NoProfile -Command "git clone https://github.com/Comfy-Org/ComfyUI.git '$THIRDPARTY/ComfyUI'; py -m pip install -r '$THIRDPARTY/ComfyUI/requirements.txt'"

AUTOMATIC1111=
install=n
installed=f
arguments=--api --listen --port 7860
detect=$THIRDPARTY/stable-diffusion-webui/webui-user.bat
command=powershell.exe -NoProfile -Command "git clone https://github.com/AUTOMATIC1111/stable-diffusion-webui.git '$THIRDPARTY/stable-diffusion-webui'"

WhisperCpp=
install=n
installed=f
arguments=
detect=$THIRDPARTY/whisper.cpp/build/bin/Release/whisper-cli.exe
command=powershell.exe -NoProfile -Command "git clone https://github.com/ggml-org/whisper.cpp.git '$THIRDPARTY/whisper.cpp'; cmake -S '$THIRDPARTY/whisper.cpp' -B '$THIRDPARTY/whisper.cpp/build'; cmake --build '$THIRDPARTY/whisper.cpp/build' --config Release"

Piper=
install=n
installed=f
arguments=
detect=piper.exe
command=powershell.exe -NoProfile -Command "py -m pip install piper-tts"

StableAudioTools=
install=n
installed=f
arguments=
detect=python:stable_audio_tools
command=powershell.exe -NoProfile -Command "py -m pip install stable-audio-tools"

AudioCraft=
install=n
installed=f
arguments=
detect=python:audiocraft
command=powershell.exe -NoProfile -Command "py -m pip install -U audiocraft"
AITECH_INSTALL_MANIFEST

os_section() {
  case "${OSTYPE:-}" in darwin*) echo UNIX;; linux*) echo LINUX;; msys*|cygwin*|win32*) echo NT;;
  *) case "$(uname -s 2>/dev/null || true)" in Darwin) echo UNIX;; Linux) echo LINUX;; MINGW*|MSYS*|CYGWIN*) echo NT;; *) echo LINUX;; esac;; esac
}
is_detected(){ local p="${1//\$THIRDPARTY/$THIRDPARTY}"; if [[ "$p" == python:* ]]; then local mod="${p#python:}" py=""; command -v python3 >/dev/null 2>&1 && py=python3 || { command -v python >/dev/null 2>&1 && py=python; }; [[ -n "$py" ]] && "$py" -c "import importlib.util,sys; sys.exit(0 if importlib.util.find_spec('$mod') else 1)" >/dev/null 2>&1; elif [[ "$p" == */* || "$p" == *\\* ]]; then [[ -e "$p" ]]; else command -v "$p" >/dev/null 2>&1; fi; }
rewrite_installed(){ local wanted="$1" state="$2" section py; section="$(os_section)"; py="$(state_python)" || return 98; "$py" - "$SELF" "$section" "$wanted" "$state" <<'PY_STATE'
import sys
from pathlib import Path
p,section,wanted,state=Path(sys.argv[1]),sys.argv[2],sys.argv[3],sys.argv[4]
lines=p.read_text(errors='replace').splitlines(); inside=False; current=None
for i,line in enumerate(lines):
    if line==f'### {section} ###': inside=True; current=None; continue
    if inside and line.startswith('### ') and line.endswith(' ###'): break
    if not inside: continue
    if line.endswith('=') and line[:-1] and all(c.isalnum() or c in '_.+-' for c in line[:-1]): current=line[:-1]
    elif current==wanted and line.startswith('installed='): lines[i]='installed='+state; break
p.write_text('\n'.join(lines)+'\n')
PY_STATE
}
state_python(){
  if command -v python3 >/dev/null 2>&1; then echo python3
  elif command -v python >/dev/null 2>&1; then echo python
  elif command -v py >/dev/null 2>&1; then echo py
  else return 1
  fi
}
normalize_name(){ printf '%s' "$1" | tr '[:upper:]' '[:lower:]' | tr -d ' ._-'; }
clear_errors(){ local section py; section="$(os_section)"; py="$(state_python)" || return 98; "$py" - "$SELF" "$section" <<'PY_CLEAR'
import sys
from pathlib import Path
p,section=Path(sys.argv[1]),sys.argv[2]
lines=p.read_text(errors='replace').splitlines(); inside=False
for i,line in enumerate(lines):
    if line==f'### {section} ###': inside=True; continue
    if inside and line.startswith('### ') and line.endswith(' ###'): break
    if inside and line.startswith('installed=error;'): lines[i]='installed=f'
p.write_text('\n'.join(lines)+'\n')
PY_CLEAR
}
install_one(){
  local program="$1" detect="$2" command_line="$3" rc=0
  if is_detected "$detect"; then rewrite_installed "$program" t; echo "[installer] $program already installed."; return 0; fi
  if [[ -z "$command_line" ]]; then rewrite_installed "$program" "error;NO_COMMAND"; echo "[installer] $program has no install command." >&2; return 20; fi
  echo "[installer] Installing $program..."
  eval "$command_line"; rc=$?
  if (( rc != 0 )); then rewrite_installed "$program" "error;CMD_${rc}"; echo "[installer] $program failed with command exit code $rc." >&2; return "$rc"; fi
  if is_detected "$detect"; then rewrite_installed "$program" t; echo "[installer] $program installed."; return 0; fi
  rewrite_installed "$program" "error;DETECT_1"; echo "[installer] $program command completed, but detection failed." >&2; return 21
}
process_record(){
  local action="$1" program="$2" install="$3" installed="$4" arguments="$5" detect="$6" command_line="$7"; shift 7 || true
  local state=f wanted
  is_detected "$detect" && state=t
  case "$action" in
    scan)
      if [[ "$state" == t ]]; then rewrite_installed "$program" t
      elif [[ "$installed" != error\;* ]]; then rewrite_installed "$program" f
      fi
      printf '%-20s installed=%s install=%s args=%s\n' "$program" "$([[ "$state" == t ]] && echo t || echo "$installed")" "$install" "$arguments"
      ;;
    list) printf '%-20s installed=%s install=%s detect=%s args=%s\n' "$program" "$installed" "$install" "$detect" "$arguments";;
    check)
      for wanted in "$@"; do
        if [[ "$(normalize_name "$program")" == "$(normalize_name "$wanted")" ]]; then
          [[ "$state" == t ]] && echo "$program|t|$arguments|$detect" || echo "$program|$installed|$arguments|$detect"
        fi
      done
      ;;
    install) [[ "${install,,}" == y ]] && install_one "$program" "$detect" "$command_line";;
    ensure)
      for wanted in "$@"; do
        [[ "$(normalize_name "$program")" == "$(normalize_name "$wanted")" ]] && install_one "$program" "$detect" "$command_line"
      done
      ;;
  esac
}
run_manifest(){
  local action="$1"; shift || true
  local section in=0 program='' install=n installed=f arguments='' detect='' command_line='' line
  section="$(os_section)"
  while IFS= read -r line || [[ -n "$line" ]]; do
    case "$line" in "### $section ###") in=1; continue;; "### "*" ###") [[ $in -eq 1 ]] && break || continue;; esac
    [[ $in -eq 1 ]] || continue
    if [[ "$line" == install=* ]]; then install="${line#install=}"
    elif [[ "$line" == installed=* ]]; then installed="${line#installed=}"
    elif [[ "$line" == arguments=* ]]; then arguments="${line#arguments=}"
    elif [[ "$line" == detect=* ]]; then detect="${line#detect=}"
    elif [[ "$line" == command=* ]]; then command_line="${line#command=}"
    elif [[ "$line" =~ ^[A-Za-z0-9_.+-]+=$ ]]; then
      [[ -n "$program" ]] && process_record "$action" "$program" "$install" "$installed" "$arguments" "$detect" "$command_line" "$@"
      program="${line%=}"; install=n; installed=f; arguments=''; detect=''; command_line=''
    fi
  done < "$SELF"
  [[ -n "$program" ]] && process_record "$action" "$program" "$install" "$installed" "$arguments" "$detect" "$command_line" "$@"
}
case "${1:---list}" in
  --list) shift; run_manifest list "$@";;
  --scan) shift; run_manifest scan "$@";;
  --check) shift; run_manifest check "$@";;
  --ensure) shift; run_manifest ensure "$@";;
  --clear-errors) clear_errors;;
  --install) shift; run_manifest install "$@";;
  *) echo 'Usage: installer.sh [--list|--scan|--check NAME...|--ensure NAME...|--clear-errors|--install]'; exit 2;;
esac
