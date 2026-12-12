#!/usr/bin/env python3.12
"""
llama_chat+display+train_b-m-e.py — Goddess Matrix Llama Engine
================================================================
Merged from:
  train_base_multimodal_decayv2.py  — Llama 4M/15M multimodal trainer
  chat_and_display_interactivev3.py — Full unified chat/display session
Mode selector (TRAIN_BASE_MODE env var or interactive prompt):
  train : Llama 4M/15M multimodal training, 7 dirs, -100 masking.
          Native PyTorch primary path; Accelerate fallback (exit 42).
  chat  : Full chat_and_display_interactivev3 session using the trained
          Llama base model — all triage, gentext, ponder, swap, CNSL,
          economy, IPC, media generation, and memory systems intact.
To use: place in session.noq/dgapi/src/ or beside AItech.sh.
AItech.sh option 3 sets TRAIN_BASE_MODE=train or =chat before calling.
"""
import os, re, json, torch, shutil, time, threading, random, sys, difflib, hashlib
import wave, struct, math, subprocess, socket, platform, select, tempfile, shlex, signal, textwrap
import disk_orchestrator
import urllib.request
from collections import deque
from http.server import BaseHTTPRequestHandler, HTTPServer

# Pillow is optional for non-image workflows, but the multimodal decay path
# needs an explicit capability flag.  Keep the import and feature flag together
# so generate_pixel_decay_records() never depends on a name created elsewhere.
try:
    from PIL import Image
    PIL_AVAILABLE = True
except ImportError:
    Image = None
    PIL_AVAILABLE = False

from transformers import LlamaConfig, LlamaForCausalLM, GPT2Tokenizer
from torch.optim import AdamW
# ─────────────────────────────────────────────────────────────────────────────
# GODDESSMATRIX TRAINING-RUNTIME INTEGRATION
# Derek Jason Gilhousen — system concept, writable memory architecture,
#                         creatures/persona integration, training design
# ChatGPT (OpenAI)      — memory registry, bounded context loader, manifest,
#                         reload/status commands, safe missing-file bootstrap
# Gemini (Pro+)         — Defragmenter, wake: qwen, some feature specific bug fixes, 
#                         optimizations, refinements, explainations, etc.
# ─────────────────────────────────────────────────────────────────────────────
try:
    import psutil
    PSUTIL = True
except ImportError:
    PSUTIL = False
from pathlib import Path
from datasets import Dataset as HFDataset
from torch.utils.data import DataLoader

global l2_cache_buffer

FFMPEG_AVAILABLE = shutil.which("ffmpeg") is not None

# =============================================================================
# MODEL SCANNER & SELECTOR
# =============================================================================
# Scans session.noq/models/ for HuggingFace model directories at startup and
# presents them as numbered options. A HuggingFace model directory is identified
# by the presence of config.json inside it.
#
# The selected path becomes MODEL_PATH for the session — both loading and all
# subsequent save_pretrained() calls write back to the same location so the
# model that was loaded is the one that accumulates live training.

_MODELS_ROOT = "session.noq/models"


# ── ESSENTIAL DIRECTORY SETUP ────────────────────────────────────────────────
# Placement contract: define the directory tree before any derived file path.
# This prevents module-import/startup code from constructing paths from names
# that have not yet been assigned.  The trainable model remains rooted in
# session.noq, while the external intake gateway intentionally lives at
# BASE_DIR/dgapi so incoming material is distinct from the model's own DGAPI.
BASE_DIR = os.getcwd()
SESSION_DIR = os.path.join(BASE_DIR, "session.noq")
DATA_DIR = os.path.join(SESSION_DIR, "data")
# Canonical model-bank path. Keep this in Essential Directory Setup because
# preset, custom (`c`), adaptive (`~`), compression, chat, and future model
# conversion paths must all resolve the same session.noq/models directory.
# Derived paths must be defined before any mode-specific code consumes them.
MODELS_DIR = os.path.join(SESSION_DIR, "models")
DGAPI_DIR = os.path.join(SESSION_DIR, "dgapi")
SYSTEM_DIR = os.path.join(DGAPI_DIR, "system")
DATAS_DIR = os.path.join(DGAPI_DIR, "datas")
# Internal dgapi overflow: parts of an absorbed source not yet understood are
# recreated here for interpretation on later processing loops, so absorption is
# lossless without retaining the source work whole. Drained as fragments resolve.
OVERFLOW_DIR = os.path.join(DGAPI_DIR, "overflow")
QUESTIONS_PATH = os.path.join(OVERFLOW_DIR, "questions.txt")
# External dgapi (book drop) — sanctioned boundary port beside session.noq.
EXT_DGAPI_DIR = os.environ.get(
    "AITECH_EXT_DGAPI_DIR",
    os.path.join(os.path.dirname(os.path.abspath(SESSION_DIR)), "dgapi"),
)
MEMORY_DIR = os.path.join(DATA_DIR, "memory")
VIRTUAL_DIR = os.path.join(DGAPI_DIR, "virtual")
# ── DGAPI TOPOLOGY ────────────────────────────────────────────────────────────
# Two dgapi folders, same four media types, opposite faces.
#
# EXTERNAL ($SET_DIR/dgapi, beside session.noq) is user-facing file IO at the
# file-manager level: the book drop. Four input folders for the four main media
# types, processed/ for input that has been dealt with, output/ for anything
# generated FOR the user. It is the one sanctioned boundary port.
#
# INTERNAL (session.noq/dgapi) is where reflection, processing, transduction,
# modulation, refinement and revision of a user-presented file happen. It
# mirrors the four media types by name, so a path translates between the two by
# swapping the root, and adds its own processed/ and intake/ that TXT files move
# between as interpretation proceeds.
EXT_BOOKS_DIR  = os.path.join(EXT_DGAPI_DIR, "books")
EXT_IMAGES_DIR = os.path.join(EXT_DGAPI_DIR, "images")
EXT_AUDIO_DIR  = os.path.join(EXT_DGAPI_DIR, "audio")
EXT_VIDEO_DIR  = os.path.join(EXT_DGAPI_DIR, "video")
EXT_PROCESSED_DIR = os.path.join(EXT_DGAPI_DIR, "processed")
EXT_OUTPUT_DIR    = os.path.join(EXT_DGAPI_DIR, "output")

INT_BOOKS_DIR  = os.path.join(DGAPI_DIR, "books")
INT_IMAGES_DIR = os.path.join(DGAPI_DIR, "images")
INT_AUDIO_DIR  = os.path.join(DGAPI_DIR, "audio")
INT_VIDEO_DIR  = os.path.join(DGAPI_DIR, "video")
INT_PROCESSED_DIR = os.path.join(DGAPI_DIR, "processed")
INT_INTAKE_DIR    = os.path.join(DGAPI_DIR, "intake")

# External media folder -> its internal counterpart. Used when deriving the
# (memory) version of an absorbed file.
INTERNAL_COUNTERPART = {
    EXT_BOOKS_DIR:  INT_BOOKS_DIR,
    EXT_IMAGES_DIR: INT_IMAGES_DIR,
    EXT_AUDIO_DIR:  INT_AUDIO_DIR,
    EXT_VIDEO_DIR:  INT_VIDEO_DIR,
}

# Names the rest of the engine already uses. INTAKE_DIR is the EXTERNAL drop
# root: that is what it has always meant here, and GPT21 is brought into line
# with it rather than the reverse, so both engines triage into one place.
INTAKE_DIR = EXT_DGAPI_DIR
BOOKS_DIR = EXT_BOOKS_DIR
IMG_INTAKE_DIR = EXT_IMAGES_DIR
AUD_INTAKE_DIR = EXT_AUDIO_DIR
VID_INTAKE_DIR = EXT_VIDEO_DIR
PROCESSED_DIR = EXT_PROCESSED_DIR          # user-visible: what has been dealt with
GENERATED_INTAKE_DIR = os.path.join(INT_INTAKE_DIR, "generated")

CODE_DIR = os.path.join(BASE_DIR, "code")
CODE_SOURCE_DIR = os.path.join(CODE_DIR, "source")
CODE_CONFIGURE_DIR = os.path.join(CODE_DIR, "configure")
CODE_BUILD_DIR = os.path.join(CODE_DIR, "build")
CODE_PROGRAM_DIR = os.path.join(CODE_DIR, "program")
CODE_COMMENTS_DIR = os.path.join(CODE_DIR, "comments")
PROGRAMMER_PREFS = os.path.join(CODE_DIR, "programmer.prefs")
for _code_dir in (CODE_SOURCE_DIR, CODE_CONFIGURE_DIR, CODE_BUILD_DIR, CODE_PROGRAM_DIR, CODE_COMMENTS_DIR):
    os.makedirs(_code_dir, exist_ok=True)
NOQ_DIR = SESSION_DIR
PROMPTS_TXT = os.path.join(DGAPI_DIR, "prompts.txt")

def _load_prompts_and_config(path=PROMPTS_TXT):
    """Load user-editable Qwen headers and bounded bridge configuration."""
    cfg, prompts = {}, {}
    current = None
    try:
        with open(path, "r", encoding="utf-8", errors="ignore") as f:
            for raw in f:
                line = raw.rstrip("\n")
                stripped = line.strip()
                if stripped.startswith("[prompt:") and stripped.endswith("]"):
                    current = stripped[len("[prompt:"):-1].strip().upper()
                    prompts[current] = []
                    continue
                if stripped == "[/prompt]":
                    current = None
                    continue
                if current is not None:
                    prompts[current].append(line)
                    continue
                if not stripped or stripped.startswith("#") or stripped in ("[config]", "[/config]"):
                    continue
                if "=" in line:
                    key, value = line.split("=", 1)
                    cfg[key.strip().upper()] = value.strip()
    except OSError:
        pass
    return cfg, {k: "\n".join(v).strip() for k, v in prompts.items()}

PROMPT_CONFIG, PROMPT_HEADERS = _load_prompts_and_config()

def _cfg_int(name, default, lo, hi):
    try: value = int(PROMPT_CONFIG.get(name, default))
    except (TypeError, ValueError): value = int(default)
    return max(int(lo), min(int(hi), value))

def _cfg_float(name, default, lo, hi):
    try: value = float(PROMPT_CONFIG.get(name, default))
    except (TypeError, ValueError): value = float(default)
    return max(float(lo), min(float(hi), value))

def _prompt_header(name, fallback):
    return PROMPT_HEADERS.get(name.upper(), "").strip() or fallback

TRAINING_MODEL_CONTEXT_CFG = _cfg_int("TRAINING_MODEL_CONTEXT_TOKENS", 8192, 256, 131072)
TRAINING_RUNTIME_CONTEXT_CFG = _cfg_int("TRAINING_RUNTIME_CONTEXT_TOKENS", 8192, 50, TRAINING_MODEL_CONTEXT_CFG)
TRAINING_TOKENIZER_MAX_CFG = _cfg_int("TRAINING_TOKENIZER_MAX_TOKENS", 2048, 128, TRAINING_MODEL_CONTEXT_CFG)
TRAINING_BATCH_SEQUENCE_CFG = _cfg_int("TRAINING_BATCH_SEQUENCE_TOKENS", 512, 64, TRAINING_MODEL_CONTEXT_CFG)
TRAINING_GENERATION_MAX_CFG = _cfg_int("TRAINING_GENERATION_MAX_NEW_TOKENS", 200, 1, 4096)
TRAINING_PONDER_MAX_CFG = _cfg_int("TRAINING_PONDER_MAX_NEW_TOKENS", 40, 1, 1024)
QWEN_RESPONSE_MAX_CFG = _cfg_int("QWEN_RESPONSE_MAX_TOKENS", 350, 16, 8192)
QWEN_ARCHIVIST_MAX_CFG = _cfg_int("QWEN_ARCHIVIST_MAX_TOKENS", 1200, 64, 16384)
QWEN_COLLISION_MAX_CFG = _cfg_int("QWEN_COLLISION_MAX_TOKENS", 40, 8, 256)
QWEN_TEMPERATURE_CFG = _cfg_float("QWEN_TEMPERATURE", 0.7, 0.0, 2.0)
QWEN_COLLISION_TEMPERATURE_CFG = _cfg_float("QWEN_COLLISION_TEMPERATURE", 0.1, 0.0, 1.0)
QWEN_HTTP_TIMEOUT_CFG = _cfg_float("QWEN_HTTP_TIMEOUT_SECONDS", 81, 1, 600)
QWEN_PORT_SCAN_TIMEOUT_CFG = _cfg_float("QWEN_PORT_SCAN_TIMEOUT_SECONDS", 0.1, 0.01, 10.0)
QWEN_SWAP_LINES_CFG = _cfg_int("QWEN_SWAP_LINES_PER_PASS", 40, 1, 4096)
QWEN_MAP_CONTEXT_ENABLED_CFG = bool(_cfg_int("QWEN_MAP_CONTEXT_ENABLED", 1, 0, 1))
QWEN_MAP_CONTEXT_MAX_CHARS_CFG = _cfg_int("QWEN_MAP_CONTEXT_MAX_CHARS", 40000, 1024, 131072)
QWEN_MODEL_NAME_CFG = PROMPT_CONFIG.get("QWEN_MODEL_NAME", "qwen2.5-coder:7b") or "qwen2.5-coder:7b"
STANDARD_MODE_DEFAULT_CFG = bool(_cfg_int("STANDARD_MODE_ENABLED", 0, 0, 1))
def _cfg_text(name, default=""):
    return str(PROMPT_CONFIG.get(name, default) or default).strip()
STANDARD_IMAGE_PROGRAM_CFG = _cfg_text("STANDARD_IMAGE_PROGRAM", "comfyui")
STANDARD_VIDEO_PROGRAM_CFG = _cfg_text("STANDARD_VIDEO_PROGRAM", "comfyui")
STANDARD_AUDIO_PROGRAM_CFG = _cfg_text("STANDARD_AUDIO_PROGRAM", "stable-audio-tools")
STANDARD_STT_PROGRAM_CFG = _cfg_text("STANDARD_STT_PROGRAM", "whisper.cpp")
STANDARD_TTS_PROGRAM_CFG = _cfg_text("STANDARD_TTS_PROGRAM", "piper")
STANDARD_MEDIA_PROGRAM_CFG = _cfg_text("STANDARD_MEDIA_PROGRAM", "ffmpeg")
STANDARD_IMAGE_ENDPOINT_CFG = _cfg_text("STANDARD_IMAGE_ENDPOINT", "http://127.0.0.1:8188")
STANDARD_VIDEO_ENDPOINT_CFG = _cfg_text("STANDARD_VIDEO_ENDPOINT", "http://127.0.0.1:8188")
STANDARD_AUDIO_ENDPOINT_CFG = _cfg_text("STANDARD_AUDIO_ENDPOINT")
STANDARD_STT_ENDPOINT_CFG = _cfg_text("STANDARD_STT_ENDPOINT")
STANDARD_TTS_ENDPOINT_CFG = _cfg_text("STANDARD_TTS_ENDPOINT")
STANDARD_IMAGE_MODEL_CFG = _cfg_text("STANDARD_IMAGE_MODEL")
STANDARD_VIDEO_MODEL_CFG = _cfg_text("STANDARD_VIDEO_MODEL")
STANDARD_AUDIO_MODEL_CFG = _cfg_text("STANDARD_AUDIO_MODEL")
STANDARD_STT_MODEL_CFG = _cfg_text("STANDARD_STT_MODEL")
STANDARD_TTS_MODEL_CFG = _cfg_text("STANDARD_TTS_MODEL")
STANDARD_IMAGE_EXTENSION_CFG = _cfg_text("STANDARD_IMAGE_EXTENSION", ".png")
STANDARD_VIDEO_EXTENSION_CFG = _cfg_text("STANDARD_VIDEO_EXTENSION", ".mp4")
STANDARD_AUDIO_EXTENSION_CFG = _cfg_text("STANDARD_AUDIO_EXTENSION", ".wav")
STANDARD_OUTPUT_DIR_CFG = _cfg_text("STANDARD_OUTPUT_DIR", "session.noq/standard_outputs")
def _cfg_host(name, default="127.0.0.1"):
    value = str(PROMPT_CONFIG.get(name, default) or default).strip()
    # Hosts are intentionally user-editable. Remove URL/protocol/path syntax so
    # socket bind/connect and URL assembly receive only a host/address value.
    value = re.sub(r"^https?://", "", value, flags=re.I).split("/", 1)[0].strip()
    return value or default

QWEN_KOBOLDCPP_PORT_CFG = _cfg_int("QWEN_KOBOLDCPP_PORT", 5001, 1, 65535)
QWEN_OLLAMA_PORT_CFG = _cfg_int("QWEN_OLLAMA_PORT", 11434, 1, 65535)
QWEN_LMSTUDIO_PORT_CFG = _cfg_int("QWEN_LMSTUDIO_PORT", 1234, 1, 65535)
QWEN_SILLYTAVERN_PORT_CFG = _cfg_int("QWEN_SILLYTAVERN_PORT", 8000, 1, 65535)
QWEN_LOCAL_PORT_CFG = _cfg_int("QWEN_LOCAL_PORT", 5678, 1, 65535)
SENSORY_LEFT_EAR_TCP_PORT_CFG = _cfg_int("SENSORY_LEFT_EAR_TCP_PORT", 6556, 1, 65535)
SENSORY_RIGHT_EAR_UDP_PORT_CFG = _cfg_int("SENSORY_RIGHT_EAR_UDP_PORT", 6556, 1, 65535)
SENSORY_MOUTH_HTTP_PORT_CFG = _cfg_int("SENSORY_MOUTH_HTTP_PORT", 6776, 1, 65535)
HEADSET_EMULATOR_TCP_PORT_CFG = _cfg_int("HEADSET_EMULATOR_TCP_PORT", 6557, 1, 65535)
HEADSET_EMULATOR_UDP_PORT_CFG = _cfg_int("HEADSET_EMULATOR_UDP_PORT", 6557, 1, 65535)
HEADSET_EMULATOR_HTTP_OUTPUT_PORT_CFG = _cfg_int("HEADSET_EMULATOR_HTTP_OUTPUT_PORT", 6777, 1, 65535)
VISION_LEFT_IMAGE_TCP_PORT_CFG = _cfg_int("VISION_LEFT_IMAGE_TCP_PORT", 6666, 1, 65535)
VISION_RIGHT_IMAGE_UDP_PORT_CFG = _cfg_int("VISION_RIGHT_IMAGE_UDP_PORT", 6666, 1, 65535)
VISION_IMAGE_OUTPUT_TCP_PORT_CFG = _cfg_int("VISION_IMAGE_OUTPUT_TCP_PORT", 5555, 1, 65535)
VISION_IMAGE_OUTPUT_UDP_PORT_CFG = _cfg_int("VISION_IMAGE_OUTPUT_UDP_PORT", 5555, 1, 65535)
VISION_VIDEO_HTTP_PORT_CFG = _cfg_int("VISION_VIDEO_HTTP_PORT", 7777, 1, 65535)

QWEN_KOBOLDCPP_IP_CFG = _cfg_host("QWEN_KOBOLDCPP_IP")
QWEN_OLLAMA_IP_CFG = _cfg_host("QWEN_OLLAMA_IP")
QWEN_LMSTUDIO_IP_CFG = _cfg_host("QWEN_LMSTUDIO_IP")
QWEN_SILLYTAVERN_IP_CFG = _cfg_host("QWEN_SILLYTAVERN_IP")
QWEN_LOCAL_IP_CFG = _cfg_host("QWEN_LOCAL_IP")
SENSORY_LEFT_EAR_TCP_IP_CFG = _cfg_host("SENSORY_LEFT_EAR_TCP_IP")
SENSORY_RIGHT_EAR_UDP_IP_CFG = _cfg_host("SENSORY_RIGHT_EAR_UDP_IP")
SENSORY_MOUTH_HTTP_IP_CFG = _cfg_host("SENSORY_MOUTH_HTTP_IP")
HEADSET_EMULATOR_TCP_IP_CFG = _cfg_host("HEADSET_EMULATOR_TCP_IP")
HEADSET_EMULATOR_UDP_IP_CFG = _cfg_host("HEADSET_EMULATOR_UDP_IP")
HEADSET_EMULATOR_HTTP_OUTPUT_IP_CFG = _cfg_host("HEADSET_EMULATOR_HTTP_OUTPUT_IP")
VISION_LEFT_IMAGE_TCP_IP_CFG = _cfg_host("VISION_LEFT_IMAGE_TCP_IP")
VISION_RIGHT_IMAGE_UDP_IP_CFG = _cfg_host("VISION_RIGHT_IMAGE_UDP_IP")
VISION_IMAGE_OUTPUT_TCP_IP_CFG = _cfg_host("VISION_IMAGE_OUTPUT_TCP_IP")
VISION_IMAGE_OUTPUT_UDP_IP_CFG = _cfg_host("VISION_IMAGE_OUTPUT_UDP_IP")
VISION_VIDEO_HTTP_IP_CFG = _cfg_host("VISION_VIDEO_HTTP_IP")

def _cfg_command(name):
    # Command templates are intentionally not shell-escaped here: they are an
    # explicit local-user execution surface. Runtime text/audio is supplied via
    # STDIN or a generated {input} temporary-file path, never interpolated as
    # shell text.
    return str(PROMPT_CONFIG.get(name, "") or "").strip()

HEADPHONE_STT_LEFT_CMD_CFG = _cfg_command("HEADPHONE_SPEECH_TO_TEXT_CMD_LEFT")
HEADPHONE_STT_RIGHT_CMD_CFG = _cfg_command("HEADPHONE_SPEECH_TO_TEXT_CMD_RIGHT")
HEADPHONE_TTS_MIC_CMD_CFG = _cfg_command("HEADPHONE_TEXT_TO_SPEECH_CMD_MIC")
VISION_IMAGE_TO_TEXT_LEFT_CMD_CFG = _cfg_command("VISION_IMAGE_TO_TEXT_CMD_LEFT")
VISION_IMAGE_TO_TEXT_RIGHT_CMD_CFG = _cfg_command("VISION_IMAGE_TO_TEXT_CMD_RIGHT")
VISION_TEXT_TO_IMAGE_TCP_CMD_CFG = _cfg_command("VISION_TEXT_TO_IMAGE_CMD_TCP")
VISION_TEXT_TO_IMAGE_UDP_CMD_CFG = _cfg_command("VISION_TEXT_TO_IMAGE_CMD_UDP")
VISION_VIDEO_TO_TEXT_HTTP_CMD_CFG = _cfg_command("VISION_VIDEO_TO_TEXT_CMD_HTTP")
STANDARD_IMAGE_COMMAND_CFG = _cfg_command("STANDARD_IMAGE_COMMAND")
STANDARD_VIDEO_COMMAND_CFG = _cfg_command("STANDARD_VIDEO_COMMAND")
STANDARD_AUDIO_COMMAND_CFG = _cfg_command("STANDARD_AUDIO_COMMAND")
STANDARD_STT_COMMAND_CFG = _cfg_command("STANDARD_STT_COMMAND")
STANDARD_TTS_COMMAND_CFG = _cfg_command("STANDARD_TTS_COMMAND")

# Hardware Ledgers
CPU_DIR = os.path.join(DGAPI_DIR, "cpu")
GPU_DIR = os.path.join(DGAPI_DIR, "gpu")
NPU_DIR = os.path.join(DGAPI_DIR, "npu")

# ── GENTEXT DYNAMIC STORE PATHS ───────────────────────────────────────────
# gentext/ holds semantic stores created dynamically when Qwen invents a
# useful filename.  These are secondary to the named schema files above.
# Defined here (alongside other DGAPI_DIR-relative paths) so GENTEXT_DIR
# is available before the structural directory creation loop below.
GENTEXT_DIR         = os.path.join(DGAPI_DIR, "gentext")
GENTEXT_SCHEMA_PATH = os.path.join(DGAPI_DIR, "gentext_schema.json")
TRIAGE_SCAN_DIRS    = [DATAS_DIR, VIRTUAL_DIR]

# Expanded Intake Folders

# CNSL RECOVERY / DEFERRED LEARNING:
# Data that cannot be safely completed during an in-place consolidation pass
# is written here so the intake scanner can recover it on the next runtime boot.


# PLUGIN REFERENCE LAYER:
# Preserve the left-side plugin registry as development metadata. The scanner
# describes available .code/.xtx tools without forcing them into the runtime.
PLUGINS_DIR = os.path.join(DATA_DIR, "plugins")
TOOLS_DIR = os.path.join(PLUGINS_DIR, "tools")
# SELF-TOOLS: the model's own tooling, held as ordinary .code plugins with .xtx
# sidecars in the same shape as tools/ and Instruments/. Keeping the registry as
# a directory of files rather than a hard-coded map means a capability is added
# by adding a file, under the plugin structural logic that already exists.
SELF_TOOLS_DIR = os.path.join(PLUGINS_DIR, "self-tools")
Instruments_DIR = os.path.join(PLUGINS_DIR, "Instruments")
NOTES_XTX = os.path.join(MEMORY_DIR, "notes.xtx")
SWAP_FILE        = os.path.join(DGAPI_DIR, "swap.txt")
# Shared with orchestrator_core — both engines log writes here so
# the orchestrator can detect and resolve cross-engine collisions.
COLLISION_LEDGER = os.path.join(SYSTEM_DIR, "write_ledger.json")
swap_token_counter = 0
ir2_input_buffer = " " # transient local text register; L2 is reserved for NPU cache state

# --- GUI TELEMETRY TOGGLE & HELPERS ---
gui_telemetry_active = False
# Self-tools pane state. The GUI already scrolls between panes with the arrow
# keys, so a view that a separate window would have carried is added there.
gui_selftools_active = False
gui_self_tool_last = "none"
gui_self_tool_history = []


def gui_self_tool_note(text, keep=6):
    """Record one line for the self-tools pane."""
    global gui_self_tool_last, gui_self_tool_history
    gui_self_tool_last = str(text)
    gui_self_tool_history.append(str(text))
    if len(gui_self_tool_history) > keep:
        gui_self_tool_history = gui_self_tool_history[-keep:]

# GUI MEMORY I/O AUDIT:
# Retain the most recent semantic read and store operation so ordinary progress
# refreshes do not erase why a named memory file was touched.
gui_last_memory_read = "none"
gui_last_memory_store = "none"
gui_progress_value = 0
gui_progress_label = "BOOT"
gui_system_message = "Initializing semantic memory"




# ── WORLD BOUNDARY ────────────────────────────────────────────────────────────
# session.noq is the world. Ordinary file operations belong inside it. A write
# outside it is not an error and not forbidden — the user may legitimately direct
# one — but it must be explicit: the full resolved path and the reason are shown
# and confirmed first. The external dgapi book drop is the one declared port and
# is exempt by design. Non-interactive contexts refuse rather than block, and the
# request is recorded for the disk orchestrator to surface for later approval.
def _boundary_pending_path():
    try:
        return os.path.join(DGAPI_DIR, "system", "pending_external_writes.txt")
    except Exception:
        return None


def confirm_external_write(target_path, reason, interactive=True):
    """Return True if writing target_path is permitted.

    Inside session.noq  -> allowed silently.
    External dgapi port -> allowed silently (sanctioned boundary port).
    Anywhere else       -> requires explicit confirmation stating path + reason.
    """
    try:
        target = os.path.realpath(str(target_path))
        world = os.path.realpath(SESSION_DIR)
        port = os.path.realpath(EXT_DGAPI_DIR)
    except Exception:
        return False

    if target == world or target.startswith(world + os.sep):
        return True
    if target == port or target.startswith(port + os.sep):
        return True

    # Record the request regardless of outcome so the orchestrator can surface it.
    try:
        pending = _boundary_pending_path()
        if pending:
            os.makedirs(os.path.dirname(pending), exist_ok=True)
            with open(pending, "a", encoding="utf-8") as fh:
                fh.write(f"{int(time.time())} | {target} | {reason}\n")
    except Exception:
        pass

    if not interactive or not sys.stdin.isatty():
        print(f"\n[BOUNDARY] Refused write outside session.noq (no user present to confirm)."
              f"\n           path   : {target}"
              f"\n           reason : {reason}"
              f"\n           Recorded for review.")
        return False

    print(f"\n\033[1;33m[BOUNDARY]\033[0m This write leaves session.noq, the model's world."
          f"\n           path   : {target}"
          f"\n           reason : {reason}")
    try:
        answer = input("           Allow this write? [y/N] ").strip().lower()
    except (EOFError, KeyboardInterrupt):
        print()
        return False
    return answer in ("y", "yes")


# ── TRAINING CONSTANTS (train_base_multimodal_decayv2) ────────────────────────
SPECIAL_TOKENS = [
    "<|system|>", "<|user|>", "<|assistant|>", "<|endoftext|>",
    "<|dict|>", "<|thesaurus|>", "<|almanac|>", "<|dramatis_personae|>",
    "<|math_codex|>", "<|subject_ref|>", "<|self_story|>",
    "<|image_start|>", "<|image_end|>", "<|video_start|>", "<|video_end|>",
]

# Training model output dirs (used by run_training_mode and run_chat_mode)
MODEL_DIR_BASE = "session.noq/models/hf_base_model"   # 15M Llama
MODEL_DIR_4M   = "session.noq/models/hf_4m_model"     # 4M  Llama

# TRAINING TERRITORY
# session.noq is the trainable model's native world. Coverage is opt-out: all
# ordinary files and folder boundaries are discovered recursively unless their
# relative path is explicitly excluded below. Specialized architectural meaning
# still comes from map data; automatic discovery only establishes awareness.
TRAINING_TERRITORY_ROOT = os.path.realpath(SESSION_DIR)
TRAINING_EXCLUDED_PATHS = (
    "venv",
    "update",
    "models",
    "archive",
    "versions.prefs",
    "asciiart.txt",
    "textart.txt",
    "chatart.txt",
    "gui.pid",
    os.path.join("data", "memory", "trash.xtx"),
    # MERGED FROM v0.1.58: the weights ledger was explicitly skipped when the
    # training corpus was gathered from BASE_DATA_DIRS. The recursive territory
    # walk that replaced that list is a superset of it and picked the ledger
    # back up. weights.txt is bookkeeping about the library rather than a book
    # in it -- a float table keyed by filename -- so it is excluded here for the
    # same reason trash.xtx is, and the exclusion now lives in one place.
    os.path.join("data", "memory", "weights.txt"),
    os.path.join("dgapi", "archive"),
    os.path.join("dgapi", "src"),
    os.path.join("dgapi", "reference_maps"),
    os.path.join("dgapi", "provenance"),
    os.path.join("dgapi", "system", "context_index"),
    os.path.join("dgapi", "system", "training_continuity"),
    os.path.join("dgapi", "gpu"),
    os.path.join("dgapi", "npu"),
    os.path.join("dgapi", "cpu"),
    os.path.join("training", "src"),
    os.path.join("training", "archive"),
    os.path.join("training", "num", "exupdate"),
    os.path.join("dgapi", "registrysimulator.pid"),
)

_TEXTLIKE_TRAINING_EXTENSIONS = {
    ".txt", ".xtx", ".md", ".rst", ".json", ".jsonl", ".csv", ".tsv",
    ".yaml", ".yml", ".xml", ".html", ".htm", ".css", ".js", ".mjs",
    ".py", ".sh", ".bash", ".zsh", ".fish", ".bat", ".cmd", ".ps1",
    ".c", ".h", ".cpp", ".hpp", ".cc", ".java", ".kt", ".swift",
    ".rs", ".go", ".rb", ".php", ".pl", ".lua", ".sql", ".toml",
    ".ini", ".cfg", ".conf", ".prefs", ".code", ".dga", ".log",
    ".asm", ".s", ".awk", ".noq",
}
_IMAGE_TRAINING_EXTENSIONS = {".png", ".jpg", ".jpeg", ".bmp"}


def _training_relpath(path):
    rel = os.path.relpath(os.path.realpath(path), TRAINING_TERRITORY_ROOT)
    if rel == ".":
        return ""
    return os.path.normpath(rel)


def _training_path_excluded(path):
    """True only for the explicit exclusion itself or descendants of a directory."""
    rel = _training_relpath(path)
    if rel.startswith(".." + os.sep) or rel == "..":
        return True
    for raw in TRAINING_EXCLUDED_PATHS:
        excluded = os.path.normpath(raw)
        if rel == excluded or rel.startswith(excluded + os.sep):
            return True
    return False



# ── SOURCE USE / PROVENANCE FRAMEWORK ────────────────────────────────────────
# The low-friction rule is intentional:
#   no meaningful provenance signal -> LEGACY_NORMAL -> preserve old behavior.
# A signal is evidence to interpret, not an accusation and not automatically a
# legal conclusion.  The same source identity can be revised when later evidence
# appears, while historical classifications remain append-only provenance events.
_NO_AI_PATTERNS = (
    "not intended for ai use", "not intended for ai training", "not for ai training",
    "do not train", "no machine learning", "no generative ai training",
    "ai training prohibited",
)
_COPYRIGHT_HINTS = ("copyright ", "©", "all rights reserved")
_POLICY_FILENAMES = ("copyright.interpret", "license.interpret", "media_rights.interpret")

# Recognition hints.  They establish a candidate/declared license state; the
# local interpretation policy decides whether that state is trainable.
_LICENSE_PATTERNS = (
    ("GPL-3.0", r"\b(?:GPL[- _]?3(?:\.0)?|GNU GENERAL PUBLIC LICENSE\s+Version\s+3)\b"),
    ("GPL-2.0", r"\b(?:GPL[- _]?2(?:\.0)?|GNU GENERAL PUBLIC LICENSE\s+Version\s+2)\b"),
    ("LGPL", r"\b(?:LGPL|GNU LESSER GENERAL PUBLIC LICENSE)\b"),
    ("AGPL", r"\b(?:AGPL|GNU AFFERO GENERAL PUBLIC LICENSE)\b"),
    ("MIT", r"\bMIT License\b|permission is hereby granted,\s*free of charge"),
    ("Apache-2.0", r"\bApache License,\s*Version\s*2\.0\b|\bApache-2\.0\b"),
    ("BSD", r"redistribution and use in source and binary forms"),
    ("CC0", r"\bCC0\b|Creative Commons Zero"),
    ("Public-Domain", r"\bpublic domain\b"),
)
_DEFAULT_TRAINABLE_LICENSES = {"MIT", "Apache-2.0", "BSD", "CC0", "Public-Domain"}

# Binary/container markers are deliberately conservative.  Seeing one means
# "protected-media evidence detected", not "we know the exact legal terms".
_PROTECTED_MEDIA_MARKERS = (
    b"pssh", b"drms", b"sinf", b"schm", b"widevine", b"playready",
    b"fairplay", b"protected content", b"content protection",
)

SOURCE_PROVENANCE_DIR = os.path.join(DGAPI_DIR, "provenance")
SOURCE_REGISTRY_PATH = os.path.join(SOURCE_PROVENANCE_DIR, "source_registry.json")
SOURCE_EVENTS_PATH = os.path.join(SOURCE_PROVENANCE_DIR, "source_events.jsonl")
QWEN_SOURCES_PATH = os.path.join(SOURCE_PROVENANCE_DIR, "qwen_sources.json")
QWEN_EVENTS_PATH = os.path.join(SOURCE_PROVENANCE_DIR, "qwen_events.jsonl")
CONTEXT_INDEX_DIR = os.path.join(SYSTEM_DIR, "context_index")
CONTEXT_EVENTS_PATH = os.path.join(CONTEXT_INDEX_DIR, "events.jsonl")
CONTEXT_COUNTERS_PATH = os.path.join(CONTEXT_INDEX_DIR, "counters.json")
FORGOTTEN_PAYLOADS_PATH = os.path.join(CONTEXT_INDEX_DIR, "forgotten_payloads.jsonl")
CORRECTION_EVENTS_PATH = os.path.join(CONTEXT_INDEX_DIR, "corrections.jsonl")
FORGOTTEN_TTL_SECONDS = 30 * 24 * 60 * 60

for _pdir in (SOURCE_PROVENANCE_DIR, CONTEXT_INDEX_DIR):
    try:
        os.makedirs(_pdir, exist_ok=True)
    except OSError:
        pass


def _source_prefix_text(path, max_bytes=32768):
    try:
        with open(path, "rb") as f:
            raw = f.read(max_bytes)
        if raw.count(b"\0") > max(8, len(raw)//20):
            return ""
        return raw.decode("utf-8", errors="ignore")
    except OSError:
        return ""


def _source_binary_probe(path, max_bytes=262144):
    try:
        with open(path, "rb") as f:
            raw = f.read(max_bytes)
    except OSError:
        return {"protected_marker": "", "sampled_bytes": 0}
    low = raw.lower()
    marker = next((m.decode("ascii", errors="ignore") for m in _PROTECTED_MEDIA_MARKERS if m in low), "")
    return {"protected_marker": marker, "sampled_bytes": len(raw)}


def _ancestor_policy_dirs(path):
    here = os.path.realpath(os.path.dirname(path))
    root = TRAINING_TERRITORY_ROOT
    while True:
        if here == root or here.startswith(root + os.sep):
            yield here
        if here == root:
            break
        parent = os.path.dirname(here)
        if parent == here or not parent.startswith(root):
            break
        here = parent


def _read_policy_overrides(path):
    flags = {}
    for directory in _ancestor_policy_dirs(path):
        for name in _POLICY_FILENAMES:
            p = os.path.join(directory, name)
            if not os.path.isfile(p):
                continue
            try:
                for raw in Path(p).read_text(encoding="utf-8", errors="ignore").splitlines():
                    line = raw.strip()
                    if not line or line.startswith("#") or "=" not in line:
                        continue
                    k, v = line.split("=", 1)
                    flags[k.strip().upper()] = v.strip()
            except OSError:
                pass
    return flags


def _nearby_license_text(path):
    for directory in _ancestor_policy_dirs(path):
        for name in ("LICENSE", "LICENSE.txt", "LICENSE.md", "COPYING", "COPYRIGHT", "NOTICE", "NOTICE.txt"):
            p = os.path.join(directory, name)
            if os.path.isfile(p):
                body = _source_prefix_text(p, 65536)
                if body:
                    return name, body
    return "", ""


def _detect_license(text):
    for license_id, pattern in _LICENSE_PATTERNS:
        if re.search(pattern, text or "", re.I | re.M):
            return license_id
    spdx = re.search(r"SPDX-License-Identifier\s*:\s*([A-Za-z0-9.+_-]+)", text or "", re.I)
    return spdx.group(1).strip() if spdx else ""


def _sha256_file(path):
    h = hashlib.sha256()
    try:
        with open(path, "rb") as f:
            while True:
                chunk = f.read(1024 * 1024)
                if not chunk:
                    break
                h.update(chunk)
        return h.hexdigest()
    except OSError:
        return ""


def _body_fingerprints(path, max_bytes=4_000_000, max_items=4096):
    """
    Bounded normalized body fingerprints.  These are deliberately independent
    of a title/license header so a later complete copy can match an earlier copy
    whose provenance header was accidentally stripped.
    """
    text = _source_prefix_text(path, max_bytes)
    if not text:
        return []
    # Drop obvious provenance/header lines from body matching only.  They remain
    # available to the classifier itself.
    kept = []
    for line in text.splitlines():
        low = line.strip().lower()
        if any(x in low for x in ("copyright", "license", "spdx-license-identifier",
                                  "all rights reserved", "author:", "publisher:")):
            continue
        kept.append(re.sub(r"\s+", " ", line).strip())
    normalized = "\n".join(x for x in kept if x)
    if not normalized:
        return []
    out = []
    # Stable overlapping chunks tolerate inserted/removed headers and modest
    # formatting differences without claiming semantic similarity is identity.
    for i in range(0, len(normalized), 128):
        chunk = normalized[i:i+256]
        if len(chunk) < 32:
            continue
        out.append(hashlib.sha256(chunk.encode("utf-8", errors="ignore")).hexdigest())
        if len(out) >= max_items:
            break
    return out


def classify_source_use(path, relpath=None, chat_rule=None):
    """
    Evidence-driven classification shared by intake and training.

    LEGACY_NORMAL is the compatibility state: no meaningful rights/governance
    signal was detected, so ordinary user-curated material keeps the existing
    behavior.  This state does NOT claim that copyright does not exist; it says
    only that no special source-policy signal was supplied or detected.
    """
    relpath = relpath if relpath is not None else os.path.basename(path)
    name = os.path.basename(path).lower()
    prefix = _source_prefix_text(path, 65536)
    low = (name + "\n" + prefix).lower()
    overrides = _read_policy_overrides(path)
    license_file, license_text = _nearby_license_text(path)
    combined_license_text = prefix + "\n" + license_text
    license_id = _detect_license(combined_license_text)
    binary = _source_binary_probe(path)

    raw = (
        overrides.get("TRAINING_ALLOWED")
        or overrides.get("ALLOW_TRAINING")
        or overrides.get("AI_TRAINING")
        or ""
    ).strip().lower()
    explicit_allow = raw in {"1", "yes", "true", "allow", "allowed"}
    explicit_deny = raw in {"0", "no", "false", "deny", "denied", "reference-only", "reference_only"}
    no_ai = next((p for p in _NO_AI_PATTERNS if p in low), "")
    copyright_signal = next((p for p in _COPYRIGHT_HINTS if p in low or p in license_text.lower()), "")
    protected_marker = binary.get("protected_marker", "")

    state = "LEGACY_NORMAL"
    mode = "TRAIN"
    evidence_class = "NONE"
    evidence_value = ""
    certainty = "UNKNOWN"
    reason = "no explicit source-policy signal detected; preserve ordinary user-curated behavior"
    policy_source = "DEFAULT_LEGACY_COMPATIBILITY"

    if no_ai:
        state, mode = "REFERENCE_ONLY", "REFERENCE_ONLY"
        evidence_class, evidence_value, certainty = "NO_AI_DECLARATION", no_ai, "DECLARED"
        reason = f"explicit source restriction: {no_ai}"
        policy_source = "SOURCE_TEXT"
    elif explicit_deny:
        state, mode = "REFERENCE_ONLY", "REFERENCE_ONLY"
        evidence_class, evidence_value, certainty = "LOCAL_POLICY", raw, "DECLARED"
        reason = "local interpretation policy denies training"
        policy_source = "INTERPRET_FILE"
    elif protected_marker:
        state, mode = "PROTECTED_MEDIA", "REFERENCE_ONLY"
        evidence_class, evidence_value, certainty = "MEDIA_PROTECTION_MARKER", protected_marker, "STRONGLY_DETECTED"
        reason = f"protected-media/container marker detected: {protected_marker}"
        policy_source = "BINARY_METADATA"
    elif explicit_allow:
        state, mode = "LICENSED_OR_USER_ALLOWED", "TRAIN"
        evidence_class, evidence_value, certainty = "LOCAL_POLICY", raw, "DECLARED"
        reason = "local interpretation policy explicitly allows training"
        policy_source = "INTERPRET_FILE"
    elif license_id:
        state = "LICENSED"
        evidence_class, evidence_value, certainty = "DECLARED_LICENSE", license_id, "DECLARED"
        policy_source = license_file or "SOURCE_TEXT"
        if license_id in _DEFAULT_TRAINABLE_LICENSES:
            mode = "TRAIN"
            reason = f"recognized permissive/public-domain declaration: {license_id}"
        else:
            mode = "REFERENCE_ONLY"
            reason = (
                f"recognized license {license_id}; no local training permission rule "
                "has been supplied for this license family"
            )
    elif copyright_signal:
        state, mode = "COPYRIGHT_DECLARED", "REFERENCE_ONLY"
        evidence_class, evidence_value, certainty = "COPYRIGHT_NOTICE", copyright_signal, "DECLARED"
        reason = f"explicit copyright signal without resolved training permission: {copyright_signal}"
        policy_source = license_file or "SOURCE_TEXT"

    # A direct chat-facing rule may narrow one operation without pretending to
    # rewrite the source's underlying legal/license state.
    if chat_rule and chat_rule.get("training_allowed") is False:
        mode = "REFERENCE_ONLY"
        reason = chat_rule.get("reason") or "user chat rule disabled training"
        policy_source = "USER_CHAT_RULE"

    return {
        "mode": mode,
        "source_state": state,
        "reason": reason,
        "path": relpath,
        "license_file": license_file,
        "license_id": license_id,
        "media_extension": Path(path).suffix.lower() or "<none>",
        "evidence_class": evidence_class,
        "evidence_value": evidence_value,
        "evidence_certainty": certainty,
        "policy_source": policy_source,
        "chat_use_allowed": True,
        "training_allowed": mode == "TRAIN",
        "reference_allowed": True,
        "direct_reuse_policy": "SOURCE_RULES_APPLY" if evidence_class != "NONE" else "NORMAL_USER_CONTEXT",
        "protected_marker": protected_marker,
    }


def classify_training_source(path, relpath):
    """Backward-compatible name used by the existing batch trainer."""
    return classify_source_use(path, relpath)


def _load_source_registry():
    try:
        data = json.loads(Path(SOURCE_REGISTRY_PATH).read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {"records": {}}
    except Exception:
        return {"records": {}}


def _save_source_registry(registry):
    try:
        os.makedirs(SOURCE_PROVENANCE_DIR, exist_ok=True)
        tmp = SOURCE_REGISTRY_PATH + ".tmp"
        Path(tmp).write_text(json.dumps(registry, indent=2, sort_keys=True), encoding="utf-8")
        os.replace(tmp, SOURCE_REGISTRY_PATH)
    except OSError:
        pass


def _append_jsonl(path, obj):
    try:
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "a", encoding="utf-8") as f:
            f.write(json.dumps(obj, sort_keys=True, ensure_ascii=False) + "\n")
    except OSError:
        pass


def _fingerprint_overlap(a, b):
    sa, sb = set(a or []), set(b or [])
    if not sa or not sb:
        return 0.0
    # containment rather than Jaccard: a complete later copy may add headers or
    # appendices while still containing the earlier incomplete body.
    return len(sa & sb) / max(1, min(len(sa), len(sb)))


def register_source_provenance(path, policy=None, logical_name=None, source_origin="local"):
    policy = dict(policy or classify_source_use(path, os.path.basename(path)))
    digest = _sha256_file(path)
    fingerprints = _body_fingerprints(path)
    registry = _load_source_registry()
    records = registry.setdefault("records", {})
    now = time.strftime("%Y-%m-%dT%H:%M:%S")
    record_id = "source:" + hashlib.sha256(
        ((digest or os.path.realpath(path)) + "|" + str(logical_name or os.path.basename(path))).encode("utf-8", errors="ignore")
    ).hexdigest()

    existing = records.get(record_id, {})
    history = list(existing.get("history", []))
    provenance_version = int(existing.get("provenance_version", 0) or 0) + 1
    rec = {
        "source_id": record_id,
        "logical_name": logical_name or os.path.basename(path),
        "last_path": os.path.realpath(path),
        "source_origin": source_origin,
        "sha256": digest,
        "body_fingerprints": fingerprints,
        "source_state": policy.get("source_state", "LEGACY_NORMAL"),
        "mode": policy.get("mode", "TRAIN"),
        "license_id": policy.get("license_id", ""),
        "evidence_class": policy.get("evidence_class", "NONE"),
        "evidence_value": policy.get("evidence_value", ""),
        "evidence_certainty": policy.get("evidence_certainty", "UNKNOWN"),
        "policy_source": policy.get("policy_source", ""),
        "provenance_version": provenance_version,
        "first_seen": existing.get("first_seen", now),
        "last_seen": now,
        "history": history,
    }
    # AutoKernel(70)-AbacusAI: roadmap item 3 — every registered source also
    # carries the canonical SourceRecord (see KNOWLEDGE CONTRACT below).
    try:
        rec["source_record"] = make_source_record(
            path, _training_relpath(path), policy,
            existing=dict(existing.get("source_record", {}), source_id=record_id, sha256=digest))
    except Exception as exc:
        rec["source_record"] = {"source_id": record_id, "error": f"{type(exc).__name__}: {exc}"}
    rec["history"].append({
        "time": now, "event": "OBSERVED",
        "state": rec["source_state"], "mode": rec["mode"],
        "evidence_class": rec["evidence_class"], "license_id": rec["license_id"],
    })
    records[record_id] = rec

    # Retroactive correction: only a stronger, explicit new provenance state may
    # automatically revise a previously LEGACY_NORMAL record.  Similarity alone
    # never turns one unrelated work into another.
    if rec["source_state"] != "LEGACY_NORMAL":
        for old_id, old in list(records.items()):
            if old_id == record_id or old.get("source_state") != "LEGACY_NORMAL":
                continue
            exact = bool(digest and digest == old.get("sha256"))
            overlap = _fingerprint_overlap(fingerprints, old.get("body_fingerprints", []))
            enough = exact or (overlap >= 0.90 and min(len(fingerprints), len(old.get("body_fingerprints", []))) >= 3)
            if not enough:
                continue
            old_version = int(old.get("provenance_version", 1) or 1) + 1
            old.setdefault("history", []).append({
                "time": now,
                "event": "RETROACTIVE_RECLASSIFICATION",
                "matched_source_id": record_id,
                "match_overlap": overlap,
                "previous_state": "LEGACY_NORMAL",
                "new_state": rec["source_state"],
                "new_mode": rec["mode"],
                "reason": rec.get("evidence_value") or rec.get("evidence_class"),
            })
            old["source_state"] = rec["source_state"]
            old["mode"] = rec["mode"]
            old["license_id"] = rec.get("license_id", "")
            old["evidence_class"] = "RETROACTIVE_MATCH:" + rec.get("evidence_class", "")
            old["evidence_value"] = rec.get("evidence_value", "")
            old["evidence_certainty"] = "STRONGLY_DETECTED" if not exact else "DECLARED_MATCH"
            old["provenance_version"] = old_version
            old["descendants_require_review"] = True
            records[old_id] = old
            _append_jsonl(SOURCE_EVENTS_PATH, old["history"][-1])

    _save_source_registry(registry)
    _append_jsonl(SOURCE_EVENTS_PATH, {
        "time": now, "event": "SOURCE_CLASSIFIED", "source_id": record_id,
        "state": rec["source_state"], "mode": rec["mode"],
        "license_id": rec["license_id"], "evidence_class": rec["evidence_class"],
        "provenance_version": provenance_version,
    })
    return rec


# ── KNOWLEDGE CONTRACT: SourceRecord / layers / namespaces / epistemic status ─
# AutoKernel(70)-AbacusAI (AItech v0.1.75-AbacusAI): roadmap items 3-6 of the
# user's "To Do List.txt", plus the item-2 follow-up "training reads the
# Learning Configuration and stamps the model".  Source of requirements: that
# roadmap.  No external code was copied.  The Java .properties reader/writer
# follows the documented java.util.Properties line format
# (https://docs.oracle.com/javase/8/docs/api/java/util/Properties.html#load-java.io.Reader-)
# so system/LearningConfiguration.java and this trainer share one file.
#
#   item 3  make_source_record()     one canonical SourceRecord per source
#           training_admission()     classify BEFORE exposure; a recursively
#                                    discovered file is no longer trained merely
#                                    because it sits inside a scanned directory
#   item 4  learning_layer_for()     ROOT / EXPERIENCE / REFERENCE
#           layer_repetitions()      independent per-layer weights
#           root_mix_records()       ROOT examples mixed back into training
#           root_checkpoint()/root_validation_guard()  checkpoint + rollback
#   item 5  namespace_for()/record_relationship()/resolve_meaning()
#   item 6  EPISTEMIC_STATUSES, append-only status history per relationship
#
# Durable data (canonical, independent of model weights):
#   dgapi/provenance/source_registry.json   rec["source_record"] (item 3)
#   dgapi/provenance/semantic_relations.json + relation_events.jsonl (items 5/6)
#   models/checkpoints/<model>-<time>/      pre-training checkpoints (item 4)
# dgapi/provenance and models are already excluded from raw training intake.

SOURCE_RECORD_FIELDS = (
    "source_id", "source_type", "creator", "provider", "title", "revision",
    "license", "license_files", "role", "training_permission",
    "copy_permission", "attribution_requirements", "parent_sources",
    "derived_sources", "prompt_ids", "simulation_ids",
    # contract bookkeeping (not in the roadmap list, needed to apply it)
    "layer", "namespace", "admission", "admission_reason", "path", "sha256",
)
LEARNING_LAYERS = ("ROOT", "EXPERIENCE", "REFERENCE")
EPISTEMIC_STATUSES = (
    "OBSERVED", "INFERRED", "TESTED", "SIMULATED",
    "USER_DEFINED", "REFERENCE_DERIVED", "PREDICTED", "UNVERIFIED",
)
SEMANTIC_RELATIONS_PATH = os.path.join(SOURCE_PROVENANCE_DIR, "semantic_relations.json")
RELATION_EVENTS_PATH = os.path.join(SOURCE_PROVENANCE_DIR, "relation_events.jsonl")
MODEL_CHECKPOINT_DIR = os.path.join(MODELS_DIR, "checkpoints")

# ROOT = generated architectural maps (prepare_graph_data.py outputs) and the
# live system schemas.  Everything else native to session.noq is EXPERIENCE
# unless evidence makes it REFERENCE.  A LAYER=ROOT|EXPERIENCE|REFERENCE line in
# copyright.interpret / license.interpret / media_rights.interpret overrides.
_ROOT_LAYER_PREFIXES = (
    os.path.join("data", "alphabet"), os.path.join("data", "num"),
    os.path.join("data", "hex"), os.path.join("data", "hexabet"),
    os.path.join("dgapi", "system"),
)
# A nested directory carrying one of these is treated as a separate external
# project (REFERENCE) rather than native material.
_FOREIGN_PROJECT_MARKERS = (
    ".git", "COPYING", "LICENSE", "LICENSE.txt", "LICENSE.md", "NOTICE",
    "Makefile", "CMakeLists.txt", "package.json", "Cargo.toml", "pyproject.toml",
    "setup.py", "go.mod", "pom.xml", "build.gradle", "meson.build", "Kconfig",
)
_BOOK_EXTENSIONS = {".txt", ".md", ".rst", ".epub", ".pdf", ".html", ".htm", ".xtx"}
_PERMISSIVE_COPY = {"MIT", "Apache-2.0", "BSD"}
_FREE_COPY = {"CC0", "Public-Domain"}

# Mirrors system/LearningConfiguration.java SETTINGS (key, training?, default).
_LEARNING_DEFAULTS = (
    ("root.preserve", True, "On"), ("root.strength", True, "Medium"),
    ("root.validation", True, "Warn"), ("weight.semantic", True, "50"),
    ("weight.expression", True, "25"), ("weight.experience", True, "25"),
    ("weight.reference", True, "25"), ("mode.book", True, "Derived maps"),
    ("mode.project", True, "Reference only"),
    ("mode.external_ai", True, "Accepted Results"),
    # AutoKernel(71)-AbacusAI: Darek's toggles (same order as the Java SETTINGS,
    # because the fingerprint is order-sensitive).
    ("self.knowledge", True, "On"), ("root.tolerance", True, "0.10"),
    ("weight.scale", True, "25"), ("mode.nested", True, "Reference only"),
    ("book.depth", True, "Grow on retrain"), ("book.max_depth", True, "5"),
    ("keep.provenance", False, "Full"), ("keep.prompts", False, "Keep"),
    ("attribution", False, "When required"),
)
# Relative ROOT-loss increase tolerated by validation.
# AutoKernel(71)-AbacusAI: now also a gear control (root.tolerance above).
_ROOT_TOLERANCE_DEFAULT = "0.10"


def _goddessmatrix_root_for_learning():
    candidates = []
    if os.environ.get("GODDESS_MATRIX_ROOT"):
        candidates.append(os.environ["GODDESS_MATRIX_ROOT"])
    try:
        for line in Path(os.path.join(SESSION_DIR, "config", "subsystems.conf")).read_text(
                encoding="utf-8", errors="ignore").splitlines():
            if line.startswith("goddessmatrix_root="):
                candidates.insert(0, line.split("=", 1)[1].strip())
    except OSError:
        pass
    workspace = os.environ.get("AUTOKERNEL_WORKSPACE", "")
    if workspace:
        candidates += [workspace, os.path.join(workspace, "GoddessMatrix")]
    for root in candidates:
        if root and os.path.isfile(os.path.join(root, "GoddessMatrix.java")):
            return os.path.realpath(root)
    return ""


def learning_configuration_path():
    root = _goddessmatrix_root_for_learning()
    return os.path.join(root, "learning", "learning_configuration.properties") if root else ""


def _props_unescape(s):
    out, i = [], 0
    while i < len(s):
        ch = s[i]
        if ch == "\\" and i + 1 < len(s):
            nxt = s[i + 1]
            if nxt == "u" and i + 5 < len(s):
                try:
                    out.append(chr(int(s[i + 2:i + 6], 16))); i += 6; continue
                except ValueError:
                    pass
            out.append({"t": "\t", "n": "\n", "r": "\r", "f": "\f"}.get(nxt, nxt)); i += 2
            continue
        out.append(ch); i += 1
    return "".join(out)


def _props_escape(s, key=False):
    out = []
    for i, ch in enumerate(s):
        if ch in "\\":
            out.append("\\\\")
        elif ch in "=:#!" or (ch == " " and (key or i == 0)):
            out.append("\\" + ch)
        elif ch in "\t\n\r\f":
            out.append({"\t": "\\t", "\n": "\\n", "\r": "\\r", "\f": "\\f"}[ch])
        elif ord(ch) > 126 or ord(ch) < 32:
            out.append("\\u%04x" % ord(ch))
        else:
            out.append(ch)
    return "".join(out)


def _read_java_properties(path):
    props = {}
    try:
        raw = Path(path).read_text(encoding="utf-8", errors="ignore").splitlines()
    except OSError:
        return props
    logical, buf = [], ""
    for line in raw:
        stripped = line.lstrip()
        if not buf and (not stripped or stripped[0] in "#!"):
            continue
        part = stripped
        trailing = len(part) - len(part.rstrip("\\"))
        if trailing % 2 == 1:
            buf += part[:-1]
            continue
        logical.append(buf + part); buf = ""
    if buf:
        logical.append(buf)
    for line in logical:
        m = re.match(r"((?:\\.|[^=:\s\\])*)\s*[=:\s]?\s*(.*)$", line)
        if m:
            props[_props_unescape(m.group(1))] = _props_unescape(m.group(2))
    return props


def load_learning_configuration():
    """Settings saved by the ChatHistory gear, with Java-side defaults."""
    path = learning_configuration_path()
    props = _read_java_properties(path) if path else {}
    cfg = {k: props.get(k, d) or d for k, _t, d in _LEARNING_DEFAULTS}
    cfg["root.tolerance"] = props.get("root.tolerance", _ROOT_TOLERANCE_DEFAULT)
    cfg["_path"] = path
    cfg["_props"] = props
    return cfg


def learning_configuration_fingerprint(cfg):
    """Same digest as LearningConfiguration.fingerprint(): first 8 SHA-256 bytes."""
    text = "".join(f"{k}={cfg.get(k, d)}\n" for k, t, d in _LEARNING_DEFAULTS if t)
    return hashlib.sha256(text.encode("utf-8")).hexdigest()[:16]


def stamp_model_learning_configuration(out_dir, cfg, extra=None):
    """Item 2 follow-up: record the configuration a model was trained under,
    both inside the checkpoint and in the shared .properties registry so the
    gear's 'Changes detected' status sees it.  The model is registered under
    its checkpoint folder name."""
    fp = learning_configuration_fingerprint(cfg)
    name = os.path.basename(os.path.normpath(out_dir))
    stamp = {"model": name, "fingerprint": fp, "time": time.strftime("%Y-%m-%dT%H:%M:%S"),
             "settings": {k: cfg.get(k, d) for k, t, d in _LEARNING_DEFAULTS if t},
             "root.tolerance": cfg.get("root.tolerance")}
    stamp.update(extra or {})
    try:
        Path(os.path.join(out_dir, "learning_configuration_stamp.json")).write_text(
            json.dumps(stamp, indent=2, sort_keys=True), encoding="utf-8")
    except OSError:
        pass
    path = cfg.get("_path") or ""
    if not path:
        return stamp
    # Re-read the file now: the user may have changed the gear while training
    # ran, and only this model's keys should be written back.
    props = _read_java_properties(path)
    for k, _t, d in _LEARNING_DEFAULTS:
        props.setdefault(k, d)
    models = [m for m in props.get("models", "").split("|") if m.strip()]
    if name not in models:
        models.append(name)
    props["models"] = "|".join(models)
    props.setdefault("default.model", name)
    props[f"model.{name}.hash"] = fp
    props[f"model.{name}.trained"] = str(int(time.time() * 1000))
    try:
        os.makedirs(os.path.dirname(path), exist_ok=True)
        body = ["#GoddessMatrix Learning Configuration (AutoKernel(70)-AbacusAI trainer stamp)"]
        body += [f"{_props_escape(k, True)}={_props_escape(v)}" for k, v in sorted(props.items())]
        tmp = path + ".tmp"
        Path(tmp).write_text("\n".join(body) + "\n", encoding="utf-8")
        os.replace(tmp, path)
    except OSError:
        pass
    return stamp


def _license_files_for(path):
    found = []
    for directory in _ancestor_policy_dirs(path):
        for name in ("LICENSE", "LICENSE.txt", "LICENSE.md", "COPYING", "COPYRIGHT", "NOTICE", "NOTICE.txt"):
            p = os.path.join(directory, name)
            if os.path.isfile(p):
                found.append(_training_relpath(p))
    return found


def _foreign_project_root(path):
    """Nearest ancestor below the territory root that looks like its own project."""
    root = TRAINING_TERRITORY_ROOT
    for directory in _ancestor_policy_dirs(path):
        if directory == root:
            break
        if any(os.path.exists(os.path.join(directory, m)) for m in _FOREIGN_PROJECT_MARKERS):
            return directory
    return ""


def learning_layer_for(relpath, policy, overrides=None, foreign_root=""):
    """Item 4: ROOT for architectural semantics, EXPERIENCE for native
    game/simulation/user-grounded material, REFERENCE for books, external
    projects, external AIs and documentation."""
    forced = str((overrides or {}).get("LAYER", "")).strip().upper()
    if forced in LEARNING_LAYERS:
        return forced, "declared LAYER in local .interpret policy"
    if foreign_root:
        return "REFERENCE", "inside a nested external project (" + _training_relpath(foreign_root) + ")"
    if (policy or {}).get("source_state") not in (None, "", "LEGACY_NORMAL", "LICENSED_OR_USER_ALLOWED"):
        return "REFERENCE", "source carries its own license/copyright/rights evidence"
    rel = os.path.normpath(relpath or "")
    if any(rel == p or rel.startswith(p + os.sep) for p in _ROOT_LAYER_PREFIXES):
        return "ROOT", "generated architectural map / live system schema"
    return "EXPERIENCE", "native session.noq material without foreign-source evidence"


def _source_type_for(path, layer, foreign_root, policy):
    ext = Path(path).suffix.lower()
    if foreign_root:
        return "EXTERNAL_PROJECT_FILE"
    if layer == "ROOT":
        return "ARCHITECTURE_MAP"
    if ext in _IMAGE_TRAINING_EXTENSIONS:
        return "IMAGE"
    if layer == "REFERENCE" and ext in _BOOK_EXTENSIONS:
        return "BOOK_OR_DOCUMENT"
    if ext in _TEXTLIKE_TRAINING_EXTENSIONS or not ext:
        return "TEXT"
    return "BINARY_OBJECT"


def _copy_permission(license_id, state):
    if state in ("REFERENCE_ONLY", "PROTECTED_MEDIA", "COPYRIGHT_DECLARED"):
        return "NO_COPY"
    if license_id in _FREE_COPY:
        return "ALLOWED"
    if license_id in _PERMISSIVE_COPY:
        return "ALLOWED_WITH_ATTRIBUTION"
    if license_id:
        return "LICENSE_TERMS_APPLY"
    # Native material with no rights signal is the user's own workspace; foreign
    # material without a license stays UNKNOWN -> handled as no-copy elsewhere.
    return "UNKNOWN"


def namespace_for(layer, title, source_type):
    """Item 5: ROOT:GoddessMatrix / SOURCE:<title> / SIMULATION:Game / EXPERIENCE:<area>."""
    if layer == "ROOT":
        return "ROOT:GoddessMatrix"
    clean = re.sub(r"[^A-Za-z0-9_.+-]+", "_", str(title or "unknown")).strip("_") or "unknown"
    if layer == "REFERENCE":
        return "SOURCE:" + clean
    if source_type in ("GAME_EVENT", "SIMULATION_EVENT"):
        return "SIMULATION:Game"
    return "EXPERIENCE:" + clean


def training_admission(path, relpath, policy, cfg=None):
    """Item 3: classify before exposure.  Returns (admission, layer, reason, info)
    where admission is CONTENT, STRUCTURAL or REFERENCE_ONLY.  Discovery alone
    never admits content: the file must classify as ROOT/EXPERIENCE with a
    nonzero weight, or as REFERENCE whose Learning Configuration mode permits
    full-text training.
    AutoKernel(71)-AbacusAI: may also return SKIPPED (mode.nested=Off)."""
    cfg = cfg or load_learning_configuration()
    overrides = _read_policy_overrides(path)
    foreign = _foreign_project_root(path)
    # AutoKernel(71)-AbacusAI: mode.nested toggle (Darek: nested projects are a
    # user choice).  "Reference only" = v70 behaviour; "Own code" trains the
    # folder as native EXPERIENCE; "Off" skips it (SKIPPED, nothing trained).
    nested_mode = cfg.get("mode.nested", "Reference only")
    if foreign and nested_mode == "Off":
        layer, layer_reason = learning_layer_for(relpath, policy, overrides, foreign)
        return "SKIPPED", layer, "nested project skipped: mode.nested=Off", {
            "overrides": overrides, "foreign_root": foreign, "layer_reason": layer_reason}
    if foreign and nested_mode == "Own code":
        foreign = ""
    layer, layer_reason = learning_layer_for(relpath, policy, overrides, foreign)
    info = {"overrides": overrides, "foreign_root": foreign, "layer_reason": layer_reason}
    if (policy or {}).get("mode") == "REFERENCE_ONLY":
        return "REFERENCE_ONLY", layer, policy.get("reason", "source policy is REFERENCE_ONLY"), info
    for directory in _ancestor_policy_dirs(path):
        if os.path.isfile(os.path.join(directory, "train.disabled")):
            return "STRUCTURAL", layer, "train.disabled marker in " + (_training_relpath(directory) or "."), info
    if layer == "REFERENCE":
        kind = "mode.project" if foreign else "mode.book"
        mode = cfg.get(kind, "")
        if kind == "mode.book" and mode == "Full text":
            return "CONTENT", layer, "REFERENCE admitted: mode.book=Full text", info
        # "Derived maps" waits for roadmap item 8 (derived reference maps); until
        # then the body is withheld and only a structural record is trained.
        # AutoKernel(71)-AbacusAI: the body is still withheld here, but the
        # territory loop now adds growing derived maps (book_map_records) for
        # mode.book=Derived maps.
        return "STRUCTURAL", layer, f"REFERENCE withheld: {kind}={mode or 'unset'}", info
    if layer_repetitions(layer, cfg) == 0:
        return "STRUCTURAL", layer, f"{layer} weight is 0 in the Learning Configuration", info
    return "CONTENT", layer, layer_reason, info


def make_source_record(path, relpath, policy, admission=None, existing=None, **extra):
    """Item 3: the canonical SourceRecord.  Unknown values stay UNKNOWN."""
    policy = dict(policy or {})
    existing = dict(existing or {})
    if admission is None:
        admission = training_admission(path, relpath, policy)
    adm, layer, reason, info = admission
    ov = info.get("overrides", {})
    title = ov.get("TITLE") or existing.get("title") or os.path.basename(path)
    source_type = ov.get("SOURCE_TYPE") or _source_type_for(path, layer, info.get("foreign_root"), policy)
    license_id = policy.get("license_id", "") or ov.get("LICENSE", "")
    digest = existing.get("sha256") or _sha256_file(path)
    rec = {
        "source_id": existing.get("source_id") or "source:" + hashlib.sha256(
            ((digest or os.path.realpath(path)) + "|" + os.path.basename(path)).encode("utf-8", "ignore")).hexdigest(),
        "source_type": source_type,
        "creator": ov.get("CREATOR") or ("AutoKernel/AItech map generator" if layer == "ROOT" else "UNKNOWN"),
        "provider": ov.get("PROVIDER") or ("external-project" if info.get("foreign_root") else "local-file"),
        "title": title,
        "revision": ov.get("REVISION") or (digest[:12] if digest else "UNKNOWN"),
        "license": license_id or "UNKNOWN",
        "license_files": _license_files_for(path),
        "role": {"ROOT": "ARCHITECTURAL_ROOT", "EXPERIENCE": "EXPERIENCE",
                 "REFERENCE": "LOGICAL_REFERENCE"}[layer],
        "training_permission": "ALLOWED" if adm == "CONTENT" else ("DENIED" if adm == "REFERENCE_ONLY" else "WITHHELD"),
        "copy_permission": ov.get("COPY") or _copy_permission(license_id, policy.get("source_state", "")),
        "attribution_requirements": ov.get("ATTRIBUTION") or (
            "credit license holder per " + license_id if license_id else
            ("UNKNOWN — keep provenance" if layer == "REFERENCE" else "none declared")),
        "parent_sources": sorted(set(existing.get("parent_sources", []) + list(extra.get("parent_sources", [])))),
        "derived_sources": sorted(set(existing.get("derived_sources", []) + list(extra.get("derived_sources", [])))),
        "prompt_ids": sorted(set(existing.get("prompt_ids", []) + list(extra.get("prompt_ids", [])))),
        "simulation_ids": sorted(set(existing.get("simulation_ids", []) + list(extra.get("simulation_ids", [])))),
        "layer": layer,
        "namespace": namespace_for(layer, ov.get("NAMESPACE_TITLE") or (
            os.path.basename(info["foreign_root"]) if info.get("foreign_root") else title), source_type),
        "admission": adm,
        "admission_reason": reason,
        "path": relpath,
        "sha256": digest,
    }
    return rec


def layer_repetitions(layer, cfg):
    """Item 4: independent layer weights.  25% == 1x (the previous behaviour),
    50% == 2x, 0 == withheld.  ROOT is always 1x here; its reinforcement is
    root_mix_records()."""
    if layer == "ROOT":
        return 1
    key = "weight.experience" if layer == "EXPERIENCE" else "weight.reference"
    try:
        w = int(float(cfg.get(key, "25")))
    except ValueError:
        w = 25
    # AutoKernel(71)-AbacusAI: the 25 above is now the weight.scale toggle
    # (percent per repetition: 10/25/50/100); 25 keeps the v70 behaviour.
    try:
        scale = max(1.0, float(cfg.get("weight.scale", "25")))
    except ValueError:
        scale = 25.0
    return 0 if w <= 0 else max(1, int(round(w / scale)))


def namespaced_records(records, source_record, cfg):
    """Items 4/5: scope each content record to its namespace/layer and apply the
    layer weight.  With root.preserve On, non-ROOT records state that they may
    not redefine ROOT:GoddessMatrix meanings."""
    if not records:
        return []
    ns = source_record.get("namespace", "")
    layer = source_record.get("layer", "EXPERIENCE")
    guard = ""
    if layer != "ROOT" and cfg.get("root.preserve", "On") == "On":
        guard = " Meanings here are scoped to " + ns + " and do not redefine ROOT:GoddessMatrix."
    head = f"<|system|> [LAYER:{layer}] [NS:{ns}] [SOURCE:{source_record.get('source_id','')[:23]}]{guard} <|endoftext|>\n"
    return [head + r for r in records] * layer_repetitions(layer, cfg)


def root_mix_records(root_records, cfg, seed=0):
    """Item 4: mix a deterministic share of ROOT examples back into the run to
    reduce drift (root.strength Off/Low/Medium/High = 0/10/25/50%)."""
    share = {"Off": 0.0, "Low": 0.10, "Medium": 0.25, "High": 0.50}.get(cfg.get("root.strength", "Medium"), 0.25)
    if not root_records or share <= 0 or cfg.get("root.preserve", "On") != "On":
        return []
    rng = random.Random(seed or 7069)
    k = max(1, int(len(root_records) * share))
    return [r for r in rng.sample(root_records, min(k, len(root_records)))]


def generate_withheld_record(relpath, source_record):
    """Structural awareness for discovered files whose content was not admitted."""
    return ("User: Interpret this classified source.\n"
            f"Assistant: [SOURCE_RECORD] path=session.noq/{relpath} layer={source_record.get('layer')} "
            f"namespace={source_record.get('namespace')} type={source_record.get('source_type')} "
            f"admission={source_record.get('admission')} reason={source_record.get('admission_reason')}. "
            "Its body was not used as training data; discovery alone does not make a file training material.")


def root_checkpoint(out_dir):
    """Item 4: checkpoint the existing model before it is overwritten."""
    if not os.path.isdir(out_dir) or not os.listdir(out_dir):
        return ""
    name = os.path.basename(os.path.normpath(out_dir))
    dest = os.path.join(MODEL_CHECKPOINT_DIR, f"{name}-{time.strftime('%Y%m%d-%H%M%S')}")
    try:
        os.makedirs(MODEL_CHECKPOINT_DIR, exist_ok=True)
        shutil.copytree(out_dir, dest)
        return dest
    except (OSError, shutil.Error) as exc:
        print(f"  [Root] checkpoint failed ({type(exc).__name__}: {exc}); training continues without rollback.")
        return ""


def _root_loss(model_dir, samples, max_length=256):
    """Mean causal-LM loss on ROOT samples (lower is better).  Returns None when
    the checkpoint cannot be evaluated comparably (e.g. compressed token IDs)."""
    if not samples or not os.path.isdir(model_dir):
        return None
    if os.path.isfile(os.path.join(model_dir, "aitech_token_compression.json")):
        return None
    try:
        tok = GPT2Tokenizer.from_pretrained(model_dir)
        # AutoKernel(71)-AbacusAI: pick the class from config.json so the GPT21
        # knowledge engine (GPT-2) can share this guard with the Llama trainer.
        try:
            model_type = json.loads(Path(os.path.join(model_dir, "config.json")).read_text(encoding="utf-8")).get("model_type", "")
        except Exception:
            model_type = ""
        model_cls = globals().get("GPT2LMHeadModel") if model_type == "gpt2" else globals().get("LlamaForCausalLM")
        if model_cls is None:
            return None
        mdl = model_cls.from_pretrained(model_dir)
        mdl.eval()
        total = 0.0; n = 0
        with torch.no_grad():
            for text in samples:
                enc = tok(text, return_tensors="pt", truncation=True, max_length=max_length)
                if enc["input_ids"].shape[1] < 2:
                    continue
                total += float(mdl(input_ids=enc["input_ids"], labels=enc["input_ids"]).loss); n += 1
        del mdl
        return total / n if n else None
    except Exception as exc:
        print(f"  [Root] validation could not load {model_dir}: {type(exc).__name__}: {exc}")
        return None


def root_validation_guard(out_dir, checkpoint_dir, root_records, cfg, interactive=True):
    """Item 4: compare ROOT loss before/after.  Warn, or (root.validation =
    Rollback) offer to restore the checkpoint when the relative regression
    exceeds root.tolerance.  Writes root_validation.json into the model."""
    mode = cfg.get("root.validation", "Warn")
    report = {"mode": mode, "checkpoint": checkpoint_dir, "time": time.strftime("%Y-%m-%dT%H:%M:%S")}
    if mode == "Off" or not root_records:
        report["result"] = "SKIPPED" if mode == "Off" else "NO_ROOT_SAMPLES"
    else:
        samples = random.Random(4).sample(root_records, min(32, len(root_records)))
        try:
            tol = max(0.0, float(cfg.get("root.tolerance", _ROOT_TOLERANCE_DEFAULT)))
        except ValueError:
            tol = float(_ROOT_TOLERANCE_DEFAULT)
        before = _root_loss(checkpoint_dir, samples) if checkpoint_dir else None
        after = _root_loss(out_dir, samples)
        report.update({"root_loss_before": before, "root_loss_after": after, "tolerance": tol})
        if before is None or after is None:
            report["result"] = "NOT_COMPARABLE"
        else:
            regression = (after - before) / max(1e-9, before)
            report["regression"] = regression
            report["result"] = "REGRESSED" if regression > tol else "OK"
            print(f"  [Root] ROOT loss before={before:.4f} after={after:.4f} regression={regression:+.1%} tolerance={tol:.0%}")
            if report["result"] == "REGRESSED":
                print("  [Root] WARNING: architectural ROOT validation regressed beyond tolerance.")
                if mode == "Rollback":
                    answer = "y"
                    if interactive:
                        try:
                            answer = input(f"  Roll back to checkpoint {checkpoint_dir}? [Y/n]: ").strip().lower() or "y"
                        except EOFError:
                            answer = "y"
                    if answer in ("y", "yes"):
                        try:
                            shutil.rmtree(out_dir)
                            shutil.copytree(checkpoint_dir, out_dir)
                            report["result"] = "ROLLED_BACK"
                            print(f"  [Root] Restored '{out_dir}' from checkpoint.")
                        except (OSError, shutil.Error) as exc:
                            report["result"] = "ROLLBACK_FAILED"
                            print(f"  [Root] rollback failed: {type(exc).__name__}: {exc}")
                    else:
                        report["result"] = "REGRESSED_KEPT_BY_USER"
    try:
        Path(os.path.join(out_dir, "root_validation.json")).write_text(
            json.dumps(report, indent=2, sort_keys=True, default=str), encoding="utf-8")
    except OSError:
        pass
    return report


def _load_relations():
    try:
        data = json.loads(Path(SEMANTIC_RELATIONS_PATH).read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {"relations": {}}
    except Exception:
        return {"relations": {}}


def _save_relations(data):
    try:
        os.makedirs(SOURCE_PROVENANCE_DIR, exist_ok=True)
        tmp = SEMANTIC_RELATIONS_PATH + ".tmp"
        Path(tmp).write_text(json.dumps(data, indent=2, sort_keys=True, ensure_ascii=False), encoding="utf-8")
        os.replace(tmp, SEMANTIC_RELATIONS_PATH)
    except OSError:
        pass


def record_relationship(subject, relation, obj, namespace, status="UNVERIFIED",
                        source_ids=None, note="", data=None):
    """Items 5/6: namespaced relationship with an evolving epistemic status.
    The key includes the namespace, so SOURCE:Linux "kernel" never overwrites
    ROOT:GoddessMatrix "kernel".  Status changes append to history; nothing
    earlier is replaced."""
    status = str(status).upper()
    if status not in EPISTEMIC_STATUSES:
        raise ValueError(f"unknown epistemic status {status!r}; expected one of {EPISTEMIC_STATUSES}")
    if not re.match(r"^[A-Z_]+:.+", str(namespace or "")):
        raise ValueError("namespace must look like KIND:Name, e.g. ROOT:GoddessMatrix or SOURCE:Linux")
    store = data if data is not None else _load_relations()
    rels = store.setdefault("relations", {})
    key = f"{namespace}|{subject}|{relation}|{obj}"
    now = time.strftime("%Y-%m-%dT%H:%M:%S")
    rel = rels.get(key) or {"namespace": namespace, "subject": subject, "relation": relation,
                            "object": obj, "status": status, "source_ids": [], "history": [],
                            "first_seen": now}
    changed = rel["status"] != status or not rel["history"]
    rel["source_ids"] = sorted(set(rel.get("source_ids", []) + list(source_ids or [])))
    if changed:
        rel["history"].append({"time": now, "from": rel["status"] if rel["history"] else None,
                               "to": status, "note": note, "source_ids": list(source_ids or [])})
        rel["status"] = status
    rel["last_seen"] = now
    rels[key] = rel
    if data is None:
        _save_relations(store)
        if changed:
            _append_jsonl(RELATION_EVENTS_PATH, {"time": now, "key": key, "status": status, "note": note})
    return rel


def resolve_meaning(subject, context_namespaces=(), data=None):
    """Item 5: every stored meaning of `subject`, ranked by the active context
    (earlier namespaces in context_namespaces win, then ROOT, then status
    strength).  Alternates are returned, never flattened away."""
    store = data if data is not None else _load_relations()
    order = {ns: i for i, ns in enumerate(context_namespaces or ())}
    strength = {s: i for i, s in enumerate(("TESTED", "OBSERVED", "USER_DEFINED", "SIMULATED",
                                             "REFERENCE_DERIVED", "INFERRED", "PREDICTED", "UNVERIFIED"))}
    hits = [r for r in store.get("relations", {}).values() if r.get("subject") == subject]
    return sorted(hits, key=lambda r: (order.get(r["namespace"], len(order) + (0 if r["namespace"].startswith("ROOT:") else 1)),
                                       strength.get(r.get("status"), 99), r["namespace"], r["relation"], r["object"]))


def relationship_training_records(limit=2000):
    """Durable relationships rendered as training text with namespace, status
    and its history, so the model sees scoped meanings and how they evolved."""
    out = []
    store = _load_relations().get("relations", {})
    for key in sorted(store)[:limit]:
        r = store[key]
        hist = " -> ".join(h["to"] for h in r.get("history", [])) or r.get("status")
        out.append("User: What relationship is recorded here, and how certain is it?\n"
                   f"Assistant: [NS:{r['namespace']}] {r['subject']} {r['relation']} {r['object']} "
                   f"status={r['status']} history={hist}. This meaning applies within {r['namespace']} "
                   "and does not replace meanings recorded in other namespaces.")
    return out

# ── KNOWLEDGE CONTRACT v71: self-knowledge + growing derived maps ──────────
# AutoKernel(71)-AbacusAI (AItech v0.1.76-AbacusAI).  Source of requirements:
# Darek's answers to the AutoKernel(70) questions:
#   "the training model should have full access to AutoKernel.sh's contents,
#    so that it can know itself first"
#   "book mode should allow dynamically creating more map data to allow that
#    retraining a model after scanning a txt or book allows a deeper
#    understanding of the data ... it should be able to work even if the user
#    does not add in a book, and the system is depending on its included txt
#    files"
#   "if there is a question about a feature ... add it to a configuration file
#    so the user can toggle either mode" -> self.knowledge, book.depth and
#    book.max_depth in the Learning Configuration (ChatHistory gear).
# No external code was copied.
#
#   self_knowledge_records()  AutoKernel.sh, every line including comments, in
#                             bounded line chunks, as ROOT:GoddessMatrix content
#                             placed FIRST in the corpus.  Chunks (not the decay
#                             modes) keep a 3 MB+ script linear in size.
#   book_map_records()        derived maps for books and the included txt/md
#                             files.  Each Train/ReTrain deepens a document's
#                             maps by one level (book.depth = Grow on retrain):
#                               1 outline + key terms
#                               2 term co-occurrence relations
#                               3 short definitions ("X is a Y")
#                               4 links to terms shared with other sources and
#                                 with AutoKernel.sh itself
#                               5 links to terms the user's interactions use
#                             Map state lives in dgapi/provenance/book_maps/,
#                             so the local database grows with the material
#                             and is independent of model weights.
# Derived maps hold terms, counts, short headings and short relation objects
# (at most four words), not the protected body text, so "Derived maps" still
# respects a book's NO_COPY / UNKNOWN copy permission.

BOOK_MAPS_DIR = os.path.join(SOURCE_PROVENANCE_DIR, "book_maps")
SELF_SOURCE_CHUNK_LINES = 80          # lines per AutoKernel.sh training record
_SELF_SOURCE_MAX_BYTES = 16_000_000   # bounded read; AutoKernel.sh is ~3.5 MB
_BOOK_MAP_MAX_BYTES = 4_000_000       # bounded read per mapped document
_MAPPABLE_TEXT_EXTENSIONS = {".txt", ".md", ".rst", ".html", ".htm", ".xtx"}
_MAP_STOPWORDS = frozenset("""
a about above after again against all also am an and any are as at be because been before being
below between both but by can could did do does doing down during each else few for from further
had has have having he her here hers herself him himself his how i if in into is it its itself just
let like may me might more most must my myself no nor not now of off on once only or other ought our
ours ourselves out over own same shall she should so some such than that the their theirs them
themselves then there these they this those through to too under until up upon us very was we were
what when where which while who whom why will with would you your yours yourself yourselves one two
said says into onto each every much many also yet still thus hence via per etc
""".split())
_SELF_SECTION_PATTERNS = (
    re.compile(r"ak40_seed_file '([^']+)'"),
    re.compile(r'write_if_changed "([^"]+)"'),
    re.compile(r"cat > \"?([^\s\"<]+)\"?\s*<<"),
    re.compile(r"GENERATE:\s*(\S+)"),
)


def autokernel_source_path():
    """Locate AutoKernel.sh: AUTOKERNEL_PATH (exported by AutoKernel itself),
    then the install workspace, then the folders above session.noq."""
    candidates = [os.environ.get("AUTOKERNEL_PATH", "").strip()]
    workspace = os.environ.get("AUTOKERNEL_WORKSPACE", "").strip()
    if workspace:
        candidates.append(os.path.join(workspace, "AutoKernel.sh"))
    here = os.path.realpath(SESSION_DIR)
    for _ in range(5):
        candidates.append(os.path.join(here, "AutoKernel.sh"))
        here = os.path.dirname(here)
    for c in candidates:
        if c and os.path.isfile(c):
            return os.path.realpath(c)
    return ""


def _read_bounded_text(path, max_bytes):
    try:
        with open(path, "rb") as fh:
            return fh.read(max_bytes).decode("utf-8", errors="ignore")
    except OSError:
        return ""


def _map_terms(text, limit=60):
    """Most frequent content words (lower-case), with counts."""
    from collections import Counter
    words = (w.lower().strip("'-") for w in re.findall(r"[A-Za-z][A-Za-z'_-]{2,}", text))
    counts = Counter(w for w in words if len(w) > 2 and w not in _MAP_STOPWORDS)
    return counts.most_common(limit)


def self_knowledge_records(cfg, source_registry=None, relation_store=None):
    """Self-knowledge: AutoKernel.sh as ROOT content, first in the corpus.
    Returns (records, source_record); ([], None) when switched off or absent."""
    if cfg.get("self.knowledge", "On") != "On":
        print("  [Self] self.knowledge=Off in the Learning Configuration; AutoKernel.sh not trained.")
        return [], None
    path = autokernel_source_path()
    if not path:
        print("  [Self] AutoKernel.sh not found (AUTOKERNEL_PATH unset); self-knowledge skipped this run.")
        return [], None
    text = _read_bounded_text(path, _SELF_SOURCE_MAX_BYTES)
    lines = text.splitlines()
    digest = _sha256_file(path) or hashlib.sha256(text.encode("utf-8", "ignore")).hexdigest()
    head = "\n".join(lines[:120])
    # License only from evidence in the script's own header ("UNKNOWN IS NOT NO").
    license_id = "GPL-2.0" if re.search(r"GPL\s*v?2|General Public License[^\n]{0,60}version 2", head, re.I) else ""
    rev = digest[:12]
    source_record = {
        "source_id": "source:" + hashlib.sha256((digest + "|AutoKernel.sh").encode("utf-8")).hexdigest(),
        "source_type": "SELF_SOURCE", "creator": "AutoKernel contributors (see changelog)",
        "provider": "local-file", "title": "AutoKernel.sh", "revision": rev,
        "license": license_id or "UNKNOWN", "license_files": [],
        "role": "ARCHITECTURAL_ROOT", "training_permission": "ALLOWED",
        "copy_permission": "LICENSE_TERMS_APPLY" if license_id else "UNKNOWN",
        "attribution_requirements": "keep the changelog and contributor credits" if license_id else "none declared",
        "parent_sources": [], "derived_sources": [], "prompt_ids": [], "simulation_ids": [],
        "layer": "ROOT", "namespace": "ROOT:GoddessMatrix", "admission": "CONTENT",
        "admission_reason": "self.knowledge=On: the system's own source is trained first",
        "path": path, "sha256": digest,
    }
    records = []
    section = "AutoKernel.sh"
    for start in range(0, len(lines), SELF_SOURCE_CHUNK_LINES):
        chunk = lines[start:start + SELF_SOURCE_CHUNK_LINES]
        label = section
        for line in chunk:                       # section for the NEXT chunk
            for pat in _SELF_SECTION_PATTERNS:
                m = pat.search(line)
                if m:
                    section = os.path.basename(m.group(1)) or section
                    break
        a, b = start + 1, start + len(chunk)
        records.append(
            f"User: Show AutoKernel.sh lines {a}-{b}.\n"
            f"Assistant: [LAYER:ROOT] [NS:ROOT:GoddessMatrix] [SELF:AutoKernel.sh rev {rev}] "
            f"[SECTION:{label}] lines {a}-{b} (comments are part of the project):\n" + "\n".join(chunk))
    if source_registry is not None:
        source_registry.setdefault("records", {}).setdefault(
            source_record["source_id"], {"source_id": source_record["source_id"], "last_path": path}
        )["source_record"] = source_record
    if relation_store is not None:
        record_relationship("AutoKernel.sh", "IS_SOURCE_TYPE", "SELF_SOURCE", "ROOT:GoddessMatrix",
                            "OBSERVED", [source_record["source_id"]],
                            "self-knowledge intake", data=relation_store)
    # Terms of the system itself feed level-4 links of the book maps.
    _save_book_map_state("self", {"source_id": source_record["source_id"], "title": "AutoKernel.sh",
                                  "namespace": "ROOT:GoddessMatrix", "sha256": digest,
                                  "terms": [t for t, _n in _map_terms(text, 200)],
                                  "updated": time.strftime("%Y-%m-%dT%H:%M:%S")})
    print(f"  [Self] AutoKernel.sh rev {rev}: {len(lines):,} lines -> {len(records):,} ROOT records (first in corpus)")
    return records, source_record


def _book_map_state_path(key):
    safe = re.sub(r"[^A-Za-z0-9_.-]+", "_", str(key).split(":")[-1])[:40] or "unknown"
    return os.path.join(BOOK_MAPS_DIR, safe + ".json")


def _load_book_map_state(key):
    try:
        data = json.loads(Path(_book_map_state_path(key)).read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {}
    except Exception:
        return {}


def _save_book_map_state(key, state):
    try:
        os.makedirs(BOOK_MAPS_DIR, exist_ok=True)
        p = _book_map_state_path(key)
        Path(p + ".tmp").write_text(json.dumps(state, indent=2, sort_keys=True, ensure_ascii=False), encoding="utf-8")
        os.replace(p + ".tmp", p)
    except OSError:
        pass


def _other_map_terms(exclude_key):
    """Term sets of every other mapped source (including AutoKernel.sh)."""
    out = {}
    try:
        names = sorted(os.listdir(BOOK_MAPS_DIR))
    except OSError:
        return out
    exclude = os.path.basename(_book_map_state_path(exclude_key))
    for name in names:
        if not name.endswith(".json") or name == exclude:
            continue
        try:
            st = json.loads(Path(os.path.join(BOOK_MAPS_DIR, name)).read_text(encoding="utf-8"))
        except Exception:
            continue
        if isinstance(st, dict) and st.get("terms"):
            out[st.get("title") or name] = (st.get("namespace", ""), set(st["terms"]))
    return out


def interaction_text(max_bytes=400_000):
    """Recent user interactions (journal.txt tail) for level-5 links."""
    try:
        with open(CHAT_LOG, "rb") as fh:
            fh.seek(0, os.SEEK_END)
            size = fh.tell()
            fh.seek(max(0, size - max_bytes))
            return fh.read().decode("utf-8", errors="ignore")
    except (OSError, NameError):
        return ""


def wants_book_maps(path, source_record, cfg):
    """Maps are built for readable text documents (user books AND the included
    txt files) outside ROOT when mode.book is Derived maps or Full text.  Files
    of a nested external project additionally need mode.project=Derived maps."""
    if Path(path).suffix.lower() not in _MAPPABLE_TEXT_EXTENSIONS:
        return False
    if source_record.get("layer") == "ROOT" or source_record.get("admission") == "REFERENCE_ONLY":
        return False
    if cfg.get("mode.book", "Derived maps") not in ("Derived maps", "Full text"):
        return False
    if source_record.get("source_type") == "EXTERNAL_PROJECT_FILE":
        return cfg.get("mode.project", "Reference only") == "Derived maps"
    return True


def book_map_records(path, source_record, cfg, relation_store=None, interactions=""):
    """Derived maps for one document at its current depth (see header).
    Returns (records, depth).  The depth grows by one per training run up to
    book.max_depth; new or changed interaction terms can add one more level."""
    text = _read_bounded_text(path, _BOOK_MAP_MAX_BYTES)
    if Path(path).suffix.lower() in (".html", ".htm"):
        text = re.sub(r"<[^>]+>", " ", text)
    if not text.strip():
        return [], 0
    key = source_record.get("source_id", path)
    state = _load_book_map_state(key)
    try:
        max_depth = min(5, max(1, int(cfg.get("book.max_depth", "5"))))
    except ValueError:
        max_depth = 5
    prev = int(state.get("depth", 0) or 0)
    if cfg.get("book.depth", "Grow on retrain") == "Fixed":
        depth, why = 1, "book.depth=Fixed"
    else:
        depth, why = (min(max_depth, prev + 1), "retrain deepens maps") if prev else (1, "first map")
    terms = _map_terms(text, 60)
    term_set = {t for t, _n in terms}
    talk = {t for t, _n in _map_terms(interactions, 400)} if interactions else set()
    talked = sorted(term_set & talk)
    if (talked and depth < max_depth and cfg.get("book.depth", "Grow on retrain") != "Fixed"
            and set(talked) - set(state.get("interaction_terms", []))):
        depth, why = depth + 1, "new interactions mention this source"
    ns = source_record.get("namespace", "EXPERIENCE:unknown")
    title = source_record.get("title", os.path.basename(path))
    status = "REFERENCE_DERIVED" if source_record.get("layer") == "REFERENCE" else "INFERRED"
    sid = [source_record.get("source_id", "")]
    tag = f"[NS:{ns}] [MAP:{title}]"
    rels = []      # (subject, relation, object) recorded in the relation store
    out = []

    # Level 1: outline + key terms.
    lines = text.splitlines()
    headings = []
    for line in lines:
        s = line.strip()
        if 3 <= len(s) <= 60 and (s.startswith("#") or re.match(r"^(chapter|part|section|book)\b", s, re.I)
                                  or (s.isupper() and len(s.split()) <= 8)):
            headings.append(s.lstrip("# ").strip())
        if len(headings) >= 40:
            break
    paragraphs = len([p for p in re.split(r"\n\s*\n", text) if p.strip()])
    out.append(f"User: Outline {title}.\nAssistant: {tag} [DEPTH:1 OUTLINE] lines={len(lines)} "
               f"paragraphs={paragraphs} headings: {'; '.join(headings) or 'none detected'}. "
               f"Key terms: {', '.join(f'{t}({n})' for t, n in terms[:25])}.")

    sentences = [s for s in re.split(r"(?<=[.!?])\s+|\n\s*\n", text) if 20 <= len(s) <= 600]
    # Level 2: term co-occurrence inside sentences.
    if depth >= 2:
        from collections import Counter
        pairs = Counter()
        for s in sentences[:20000]:
            present = sorted({w.lower() for w in re.findall(r"[A-Za-z][A-Za-z'_-]{2,}", s)} & term_set)
            for i in range(len(present)):
                for j in range(i + 1, len(present)):
                    pairs[(present[i], present[j])] += 1
        top = [(a, b, n) for (a, b), n in pairs.most_common(40) if n >= 2]
        if top:
            out.append(f"User: Which ideas go together in {title}?\nAssistant: {tag} [DEPTH:2 RELATIONS] "
                       + "; ".join(f"{a} with {b} ({n}x)" for a, b, n in top) + ".")
            rels += [(a, "CO_OCCURS_WITH", b) for a, b, _n in top]
    # Level 3: short definitions whose subject is a key term.
    if depth >= 3:
        defs = []
        pat = re.compile(r"\b([A-Za-z][\w-]{2,})\s+(is|are|means|refers to)\s+(?:an?\s+|the\s+)?"
                         r"([A-Za-z][\w-]+(?:\s+[A-Za-z][\w-]+){0,3})")
        for s in sentences:
            m = pat.search(s)
            if m and m.group(1).lower() in term_set:
                obj = " ".join(w for w in m.group(3).split() if w.lower() not in _MAP_STOPWORDS) or m.group(3)
                defs.append((m.group(1).lower(), "IS_A" if m.group(2) in ("is", "are") else "MEANS", obj.lower()))
            if len(defs) >= 40:
                break
        defs = list(dict.fromkeys(defs))
        if defs:
            out.append(f"User: How does {title} define its key terms?\nAssistant: {tag} [DEPTH:3 DEFINITIONS] "
                       + "; ".join(f"{a} {r.replace('_', ' ').lower()} {o}" for a, r, o in defs) + ".")
            rels += defs
    # Level 4: links to other mapped sources and to AutoKernel.sh itself.
    if depth >= 4:
        links = []
        for other, (other_ns, other_terms) in sorted(_other_map_terms(key).items()):
            shared = [t for t, _n in terms if t in other_terms][:15]
            if shared:
                links.append((other, other_ns, shared))
        for other, other_ns, shared in links[:20]:
            out.append(f"User: What does {title} share with {other}?\nAssistant: {tag} [DEPTH:4 LINKS] "
                       f"shared terms with {other} ({other_ns or 'unknown namespace'}): {', '.join(shared)}. "
                       f"Each meaning stays inside its own namespace.")
            rels.append((title, "SHARES_TERMS_WITH", other))
    # Level 5: links to the user's interactions.
    if depth >= 5 and talked:
        out.append(f"User: Which parts of {title} have come up in our conversations?\nAssistant: {tag} "
                   f"[DEPTH:5 INTERACTIONS] interactions use these terms from {title}: {', '.join(talked[:40])}.")
        rels += [(t, "DISCUSSED_IN_INTERACTIONS", title) for t in talked[:40]]

    if relation_store is not None:
        for subj, rel, obj in rels:
            record_relationship(subj, rel, obj, ns, status, sid, f"derived map depth {depth}", data=relation_store)
    state.update({"source_id": key, "title": title, "namespace": ns, "path": source_record.get("path", path),
                  "sha256": source_record.get("sha256", ""), "depth": depth, "max_depth": max_depth,
                  "runs": int(state.get("runs", 0) or 0) + 1, "depth_reason": why,
                  "terms": [t for t, _n in terms], "interaction_terms": talked,
                  "updated": time.strftime("%Y-%m-%dT%H:%M:%S")})
    _save_book_map_state(key, state)
    return out, depth


def detect_chat_governance(text):
    """
    Chat stays low-friction by default.  Only explicit current-context rules
    narrow training/reference operations.
    """
    s = str(text or "")
    low = s.lower()
    if re.search(r"\b(?:do not|don't)\s+(?:use\s+(?:this|that)\s+for\s+)?train(?:ing)?\b", low) \
       or re.search(r"\breference[- ]only\b", low):
        return {"training_allowed": False, "chat_use_allowed": True,
                "reason": "user explicitly requested reference-only/no-training handling"}
    if re.search(r"\b(?:nda|confidential|private contract|under contract)\b", low) and \
       re.search(r"\b(?:this|that|following|file|work|data)\b", low):
        return {"training_allowed": False, "chat_use_allowed": True,
                "reason": "user supplied a confidentiality/contract governance cue"}
    return {"training_allowed": True, "chat_use_allowed": True,
            "reason": "no explicit chat-facing restriction supplied"}


def detect_user_declared_provenance(text):
    """Extract user assertions without upgrading them to independently verified facts."""
    s = str(text or "")
    claims = []
    models = r"(ChatGPT|Claude|Gemini|Qwen|GPT[- ]?\d+(?:\.\d+)?|Llama|Mistral|Copilot)"
    for m in re.finditer(rf"\b({models})\s+(?:made|generated|wrote|created)\s+(?:this|that|it)\b", s, re.I):
        claims.append({"authorship_class": "MODEL_GENERATED",
                       "declared_creator": m.group(1), "declared_by": "USER",
                       "confidence": "USER_ASSERTED"})
    for m in re.finditer(rf"\bI\s+(?:made|created|wrote)\s+(?:this|that|it)\s+with\s+({models})\b", s, re.I):
        claims.append({"authorship_class": "COLLABORATIVE",
                       "human_creator": "USER", "model_assistant": m.group(1),
                       "declared_by": "USER", "confidence": "USER_ASSERTED"})
    for m in re.finditer(r"\bmy friend(?:\s+([A-Z][A-Za-z0-9_.-]{1,40}))?\s+(?:made|created|wrote|generated)\s+(?:this|that|it)\b", s):
        claims.append({"authorship_class": "HUMAN_CREATED",
                       "declared_creator": m.group(1) or "UNNAMED_FRIEND",
                       "declared_by": "USER", "confidence": "USER_ASSERTED"})
    return claims


def unknown_character_encoding_map(text, max_unique=64):
    """
    Lossless fallback for characters outside AItech's native printable ASCII
    layer.  Preserve the glyph, code point, UTF-8 bytes and bits so later
    teaching can attach linguistic meaning without data loss.
    """
    seen = set()
    rows = []
    for ch in str(text or ""):
        if ch in "\n\r\t" or 0x20 <= ord(ch) <= 0x7E:
            continue
        if ch in seen:
            continue
        seen.add(ch)
        raw = ch.encode("utf-8", errors="surrogatepass")
        rows.append({
            "glyph": ch,
            "codepoint": f"U+{ord(ch):04X}",
            "utf8_hex": " ".join(f"{b:02X}" for b in raw),
            "binary": " ".join(f"{b:08b}" for b in raw),
        })
        if len(rows) >= max_unique:
            break
    if not rows:
        return ""
    lines = ["[UNRECOGNIZED_CHARACTER_ENCODING]",
             "OBSERVATION=character is outside native printable character layer; preserve before interpretation"]
    for row in rows:
        lines.append(
            f"glyph={row['glyph']} codepoint={row['codepoint']} "
            f"utf8={row['utf8_hex']} bits={row['binary']}"
        )
    lines.append("[/UNRECOGNIZED_CHARACTER_ENCODING]")
    return "\n".join(lines)


# ── CONTEXT POSITION / CORRECTION INDEX ──────────────────────────────────────
def _load_context_counters():
    try:
        data = json.loads(Path(CONTEXT_COUNTERS_PATH).read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {}
    except Exception:
        return {}


def _save_context_counters(data):
    try:
        os.makedirs(CONTEXT_INDEX_DIR, exist_ok=True)
        tmp = CONTEXT_COUNTERS_PATH + ".tmp"
        Path(tmp).write_text(json.dumps(data, indent=2, sort_keys=True), encoding="utf-8")
        os.replace(tmp, CONTEXT_COUNTERS_PATH)
    except OSError:
        pass


def record_context_event(kind, content="", metadata=None):
    counters = _load_context_counters()
    key_map = {
        "ASSISTANT_RESPONSE": "assistant_responses",
        "FILE_UPLOAD": "file_uploads",
        "FILE_ANALYSIS": "file_analyses",
        "USER_CHAT": "user_turns",
    }
    key = key_map.get(kind, "other_events")
    counters[key] = int(counters.get(key, 0) or 0) + 1
    counters["all_events"] = int(counters.get("all_events", 0) or 0) + 1
    _save_context_counters(counters)
    raw_content = str(content or "")
    normalized_for_hash = re.sub(r"\\s+", " ", raw_content).strip()
    semantic_tags = sorted({
        w.lower() for w in re.findall(r"[A-Za-z0-9_]{4,}", raw_content)
        if w.lower() not in {
            "that","this","with","from","have","what","when","then","they","their",
            "there","would","could","should","about","because","which","while",
            "user","assistant","system","file","response"
        }
    })[:80]
    event = {
        "event_id": f"E{counters['all_events']:08d}",
        "kind": kind,
        "category_index": counters[key],
        "time": time.strftime("%Y-%m-%dT%H:%M:%S"),
        "content": raw_content[:24000],
        "content_hash": hashlib.sha256(normalized_for_hash.encode("utf-8", errors="ignore")).hexdigest(),
        "semantic_tags": semantic_tags,
        "current_relevance": "DEFERRED",
        "relevance_revision": 1,
        "metadata": metadata or {},
    }
    _append_jsonl(CONTEXT_EVENTS_PATH, event)
    return event


def _read_context_events():
    rows = []
    try:
        with open(CONTEXT_EVENTS_PATH, "r", encoding="utf-8", errors="ignore") as f:
            for line in f:
                try:
                    rows.append(json.loads(line))
                except Exception:
                    pass
    except OSError:
        pass
    return rows


def _context_event_distances(events):
    """Return category-relative distances without rewriting historical events."""
    totals = {}
    for e in events:
        k = e.get("kind")
        totals[k] = totals.get(k, 0) + 1
    seen = dict(totals)
    result = {}
    for e in reversed(events):
        kind = e.get("kind")
        idx = int(e.get("category_index", seen.get(kind, 0)) or 0)
        result[e.get("event_id")] = {
            "responses_ago": (totals.get("ASSISTANT_RESPONSE", 0) - idx + 1)
                if kind == "ASSISTANT_RESPONSE" else None,
            "uploads_ago": (totals.get("FILE_UPLOAD", 0) - idx + 1)
                if kind == "FILE_UPLOAD" else None,
            "file_analyses_ago": (totals.get("FILE_ANALYSIS", 0) - idx + 1)
                if kind == "FILE_ANALYSIS" else None,
            "user_turns_ago": (totals.get("USER_CHAT", 0) - idx + 1)
                if kind == "USER_CHAT" else None,
        }
    return result


def longitudinal_context_for_prompt(prompt_text, max_chars=4200, max_hits=6):
    """
    Revisit older raw conversation/file events when a new prompt makes them
    relevant. Relevance is an interpretation layer; the original event remains
    immutable. A low score means "not selected now", never "irrelevant forever".
    """
    prompt = str(prompt_text or "")
    words = {
        w.lower() for w in re.findall(r"[A-Za-z0-9_]{4,}", prompt)
        if w.lower() not in {
            "that","this","with","from","have","what","when","then","they","their",
            "there","would","could","should","about","because","which","while",
            "user","assistant","system","file","response"
        }
    }
    if not words:
        return ""
    events = _read_context_events()
    if not events:
        return ""
    # Exclude the newest user turn itself and control-only forget payload records.
    scored = []
    for e in events[:-1]:
        if e.get("kind") not in {"USER_CHAT","ASSISTANT_RESPONSE","FILE_UPLOAD","FILE_ANALYSIS"}:
            continue
        content = str(e.get("content", ""))
        if "[FORGOTTEN CONTENT" in content:
            continue
        tags = set(e.get("semantic_tags") or [])
        if not tags:
            tags = {w.lower() for w in re.findall(r"[A-Za-z0-9_]{4,}", content)}
        overlap = words & tags
        if not overlap:
            continue
        score = len(overlap) / max(1.0, len(words) ** 0.5)
        scored.append((score, len(overlap), e, sorted(overlap)))
    if not scored:
        return ""
    scored.sort(key=lambda row: (row[0], row[1], row[2].get("event_id","")), reverse=True)
    distances = _context_event_distances(events)
    lines = [
        "[LONGITUDINAL_CONTEXT]",
        "RULE=Older observations may become relevant later. Preserve raw statement separately from current interpretation.",
    ]
    selected = []
    for score, _, e, overlap in scored[:max_hits]:
        d = distances.get(e.get("event_id"), {})
        distance_bits = [f"{k}={v}" for k, v in d.items() if v is not None]
        excerpt = re.sub(r"\\s+", " ", str(e.get("content",""))).strip()[:700]
        lines.append(
            f"event_id={e.get('event_id')} kind={e.get('kind')} "
            f"match_terms={','.join(overlap[:12])} {' '.join(distance_bits)}\n"
            f"raw_excerpt={excerpt}"
        )
        selected.append(e.get("event_id"))
    link_event = {
        "time": time.strftime("%Y-%m-%dT%H:%M:%S"),
        "event": "RELEVANCE_LINK",
        "prompt_hash": hashlib.sha256(prompt.encode("utf-8", errors="ignore")).hexdigest(),
        "linked_event_ids": selected,
        "rule": "new context increased present relevance; historical event content unchanged",
    }
    _append_jsonl(CONTEXT_EVENTS_PATH, link_event)
    lines.append("[/LONGITUDINAL_CONTEXT]")
    return "\n".join(lines)[:max_chars]


# ── PEER ENGINE ROLE / PARITY CONTRACT ───────────────────────────────────────
ENGINE_ROLE_PATH = os.path.join(CONTEXT_INDEX_DIR, "engine_roles.json")
AITECH_ENGINE_PROTOCOL_VERSION = 1
AITECH_SHARED_CAPABILITY_REVISION = 65
_SHARED_ENGINE_CAPABILITIES = {
    "source_provenance": 65,
    "qwen_identity": 65,
    "correction_cache": 65,
    "context_index": 65,
    "longitudinal_relevance": 65,
    "unicode_fallback": 65,
    "user_governance": 65,
    "prosody_planning": 65,
}


def _pid_alive(pid):
    try:
        pid = int(pid)
        if pid <= 0:
            return False
        os.kill(pid, 0)
        return True
    except Exception:
        return False


def _load_engine_roles():
    try:
        data = json.loads(Path(ENGINE_ROLE_PATH).read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {}
    except Exception:
        return {}


def _save_engine_roles(data):
    try:
        os.makedirs(CONTEXT_INDEX_DIR, exist_ok=True)
        tmp = ENGINE_ROLE_PATH + ".tmp"
        Path(tmp).write_text(json.dumps(data, indent=2, sort_keys=True), encoding="utf-8")
        os.replace(tmp, ENGINE_ROLE_PATH)
    except OSError:
        pass


def register_peer_engine(engine_name, specialization=None):
    """
    Activation order establishes default PRIMARY/SECONDARY orchestration only.
    Both peers expose the same shared contract; specialization advertises model
    strengths without removing any shared role from the other engine.
    """
    name = str(engine_name).upper()
    state = _load_engine_roles()
    peers = state.setdefault("peers", {})
    # Remove stale crashed processes before assigning order.
    for other in list(peers):
        if peers[other].get("active") and not _pid_alive(peers[other].get("pid")):
            peers[other]["active"] = False
    now = time.time()
    rec = peers.get(name, {})
    if not rec.get("active"):
        rec["activated_epoch"] = now
    rec.update({
        "active": True,
        "pid": os.getpid(),
        "protocol_version": AITECH_ENGINE_PROTOCOL_VERSION,
        "shared_capability_revision": AITECH_SHARED_CAPABILITY_REVISION,
        "capabilities": dict(_SHARED_ENGINE_CAPABILITIES),
        "specialization": specialization or {},
        "last_seen_epoch": now,
    })
    peers[name] = rec
    ordered = sorted(
        (n for n,r in peers.items() if r.get("active")),
        key=lambda n: float(peers[n].get("activated_epoch", now))
    )
    state["activation_order"] = ordered
    state["primary_engine"] = ordered[0] if ordered else None
    state["secondary_engine"] = ordered[1] if len(ordered) > 1 else None
    state.setdefault("role_assignment", {
        "semantic_intent": "PRIMARY",
        "lexical_selection": "PRIMARY",
        "secondary_review": "SECONDARY",
        "prosody_planning": "SECONDARY",
        "final_response": "PRIMARY",
    })
    state["updated_epoch"] = now
    _save_engine_roles(state)
    return state


def unregister_peer_engine(engine_name):
    state = _load_engine_roles()
    peers = state.setdefault("peers", {})
    name = str(engine_name).upper()
    if name in peers:
        peers[name]["active"] = False
        peers[name]["last_seen_epoch"] = time.time()
    ordered = sorted(
        (n for n,r in peers.items() if r.get("active") and _pid_alive(r.get("pid"))),
        key=lambda n: float(peers[n].get("activated_epoch", 0))
    )
    state["activation_order"] = ordered
    state["primary_engine"] = ordered[0] if ordered else None
    state["secondary_engine"] = ordered[1] if len(ordered) > 1 else None
    state["updated_epoch"] = time.time()
    _save_engine_roles(state)


def peer_engine_context(engine_name):
    state = register_peer_engine(engine_name)
    peers = state.get("peers", {})
    me = peers.get(str(engine_name).upper(), {})
    role = "PRIMARY" if state.get("primary_engine") == str(engine_name).upper() else (
        "SECONDARY" if state.get("secondary_engine") == str(engine_name).upper() else "ACTIVE_PEER"
    )
    return (
        "[PEER_ENGINE_CONTRACT]\n"
        f"engine={str(engine_name).upper()} role={role}\n"
        f"activation_order={state.get('activation_order', [])}\n"
        f"role_assignment={json.dumps(state.get('role_assignment', {}), sort_keys=True)}\n"
        f"shared_capability_revision={me.get('shared_capability_revision')}\n"
        "RULE=Role is runtime-selectable; architecture does not permanently own semantic, lexical, review, or prosody work.\n"
        "VOICE_RULE=Voice is a separate capability consumer; both peers may plan prosody or character/phoneme intent.\n"
        "[/PEER_ENGINE_CONTRACT]"
    )


_ORDINALS = {
    "first": 1, "second": 2, "third": 3, "fourth": 4, "fifth": 5,
    "sixth": 6, "seventh": 7, "eighth": 8, "ninth": 9, "tenth": 10,
}


def _select_response_span(content, prompt):
    low = str(prompt or "").lower()
    n = None
    unit = None
    m = re.search(r"\b(\d+)(?:st|nd|rd|th)?\s+(paragraph|sentence|line)\b", low)
    if m:
        n, unit = int(m.group(1)), m.group(2)
    else:
        for word, number in _ORDINALS.items():
            m = re.search(rf"\b{word}\s+(paragraph|sentence|line)\b", low)
            if m:
                n, unit = number, m.group(1)
                break
    if not n or n < 1:
        return content
    if unit == "paragraph":
        parts = [p.strip() for p in re.split(r"\n\s*\n", content) if p.strip()]
    elif unit == "line":
        parts = [p for p in content.splitlines() if p.strip()]
    else:
        parts = [p.strip() for p in re.split(r"(?<=[.!?])\s+", content) if p.strip()]
    return parts[n-1] if n <= len(parts) else content


def relative_context_reference(prompt, max_chars=5000):
    low = str(prompt or "").lower()
    patterns = (
        (r"\b(\d+)\s+(?:assistant\s+)?responses?\s+ago\b", "ASSISTANT_RESPONSE"),
        (r"\b(\d+)\s+(?:file\s+)?uploads?\s+ago\b", "FILE_UPLOAD"),
        (r"\b(\d+)\s+(?:file\s+)?analys(?:is|es)\s+ago\b", "FILE_ANALYSIS"),
    )
    events = _read_context_events()
    for pattern, kind in patterns:
        m = re.search(pattern, low)
        if not m:
            continue
        ago = int(m.group(1))
        matching = [e for e in events if e.get("kind") == kind]
        if ago < 1 or ago > len(matching):
            return f"[RELATIVE_CONTEXT] requested={ago} {kind} events ago; no indexed event exists at that distance.[/RELATIVE_CONTEXT]"
        event = matching[-ago]
        selected = _select_response_span(str(event.get("content", "")), prompt)
        return (
            f"[RELATIVE_CONTEXT event_id={event.get('event_id')} kind={kind} "
            f"category_index={event.get('category_index')}]\n"
            f"{selected[:max_chars]}\n[/RELATIVE_CONTEXT]"
        )
    return ""


def _cleanup_forgotten_payloads():
    now = time.time()
    kept = []
    try:
        with open(FORGOTTEN_PAYLOADS_PATH, "r", encoding="utf-8", errors="ignore") as f:
            for line in f:
                try:
                    item = json.loads(line)
                except Exception:
                    continue
                if float(item.get("expires_epoch", 0) or 0) > now:
                    kept.append(item)
    except OSError:
        return []
    try:
        with open(FORGOTTEN_PAYLOADS_PATH, "w", encoding="utf-8") as f:
            for item in kept:
                f.write(json.dumps(item, ensure_ascii=False, sort_keys=True) + "\n")
    except OSError:
        pass
    return kept


def forget_context_for_prompt(prompt, max_chars=3500):
    low = str(prompt or "").lower()
    asks_payload = bool(re.search(r"\bwhat did you forget\b|\bwhat was forgotten\b", low))
    asks_reason = bool(re.search(r"\b(?:do you )?remember why\b|\bwhy did (?:you|i) forget\b|\bwhy was .*forgot", low))
    if not asks_payload and not asks_reason:
        return ""
    payloads = _cleanup_forgotten_payloads()
    corrections = []
    try:
        with open(CORRECTION_EVENTS_PATH, "r", encoding="utf-8", errors="ignore") as f:
            for line in f:
                try:
                    corrections.append(json.loads(line))
                except Exception:
                    pass
    except OSError:
        pass
    lines = ["[FORGET_CONTEXT]"]
    if asks_payload:
        if payloads:
            last = payloads[-1]
            lines.append("RECOVERABLE_FORGOTTEN_PAYLOAD=" + str(last.get("payload", ""))[:max_chars])
            lines.append("NOTE=payload remains inside the temporary 30-day recovery index")
        else:
            lines.append("RECOVERABLE_FORGOTTEN_PAYLOAD=UNAVAILABLE")
            lines.append("NOTE=the temporary payload index is empty/cleared/expired; do not reconstruct the deleted payload")
    if asks_reason:
        if corrections:
            last = corrections[-1]
            lines.append("LAST_DURABLE_CORRECTION_REASON=" + str(last.get("reason", "UNKNOWN")))
            lines.append("LAST_DURABLE_REPLACEMENT=" + str(last.get("replacement", "UNKNOWN")))
            lines.append("NOTE=reason/change logic survives independently of the forgotten payload")
        else:
            lines.append("LAST_DURABLE_CORRECTION_REASON=UNKNOWN")
    lines.append("[/FORGET_CONTEXT]")
    return "\n".join(lines)


def process_forget_command(user_text, last_response, session_history_text):
    """
    Returns (handled, new_session_history, message).  The payload cache is
    recoverable for 30 days; durable correction logic never stores enough data
    to recreate a payload after the cache is cleared unless the user supplies
    that content again.
    """
    raw = str(user_text or "").strip()
    low = raw.lower()
    _cleanup_forgotten_payloads()

    if low in {"clear index", "clear forgotten index", "clear forget index"}:
        try:
            Path(FORGOTTEN_PAYLOADS_PATH).write_text("", encoding="utf-8")
        except OSError:
            pass
        event = {
            "time": time.strftime("%Y-%m-%dT%H:%M:%S"),
            "event": "FORGOTTEN_INDEX_CLEARED",
            "reason": "user explicitly cleared recoverable forgotten payload cache",
            "replacement": "",
        }
        _append_jsonl(CORRECTION_EVENTS_PATH, event)
        return True, session_history_text, "[Forget Index] Recoverable forgotten payloads cleared; durable correction logic retained."

    if re.match(r"^forget\s+(?:that|this)\b", low):
        target = str(last_response or "")
        if not target:
            return True, session_history_text, "[Forget Index] No previous assistant payload is available to forget."
        replacement = ""
        reason = "user requested forgetting/correction"
        rm = re.search(r"\breplace\s+it\s+with\s+(.+)$", raw, re.I | re.S)
        if rm:
            replacement = rm.group(1).strip()
        bm = re.search(r"\bbecause\s+(.+?)(?=\breplace\s+it\s+with\b|$)", raw, re.I | re.S)
        if bm:
            reason = bm.group(1).strip()
        now = time.time()
        payload = {
            "forgotten_id": "forgot:" + hashlib.sha256((target + str(now)).encode("utf-8", errors="ignore")).hexdigest(),
            "forgotten_at": time.strftime("%Y-%m-%dT%H:%M:%S"),
            "expires_epoch": now + FORGOTTEN_TTL_SECONDS,
            "payload": target,
            "target_hash": hashlib.sha256(target.encode("utf-8", errors="ignore")).hexdigest(),
        }
        _append_jsonl(FORGOTTEN_PAYLOADS_PATH, payload)
        correction = {
            "time": payload["forgotten_at"],
            "event": "USER_CORRECTION",
            "target_hash": payload["target_hash"],
            "reason": reason,
            "replacement": replacement,
            "derived_logic": "old payload superseded; conclusions depending on it may require reevaluation",
        }
        _append_jsonl(CORRECTION_EVENTS_PATH, correction)
        # Remove the active textual payload when it is still present in RAM.
        new_hist = session_history_text
        pos = new_hist.rfind(target)
        if pos >= 0:
            new_hist = new_hist[:pos] + "[FORGOTTEN CONTENT — correction logic retained]" + new_hist[pos+len(target):]
        if replacement:
            new_hist += f"\n[USER CORRECTION] Previous payload superseded. Replacement: {replacement}. Reason: {reason}\n"
        return True, new_hist, "[Forget Index] Previous payload removed from active use; recovery copy expires in 30 days. Correction logic retained."

    # Reintroduction after a cleared/expired payload is new provenance, not recall.
    rm = re.match(r"^replace\s+that\s+with\s+(.+)$", raw, re.I | re.S)
    if rm:
        replacement = rm.group(1).strip()
        event = {
            "time": time.strftime("%Y-%m-%dT%H:%M:%S"),
            "event": "USER_REINTRODUCED_CONTENT",
            "reason": "user supplied replacement/reconstruction",
            "replacement": replacement,
            "provenance": "USER_REINTRODUCED_NOT_CACHE_RECOVERY",
        }
        _append_jsonl(CORRECTION_EVENTS_PATH, event)
        return False, session_history_text, ""

    return False, session_history_text, ""


def _reference_index_path():
    p=os.path.join(SESSION_DIR,"dgapi","reference_maps","restricted_sources.jsonl")
    os.makedirs(os.path.dirname(p),exist_ok=True); return p

def index_reference_only_source(path,relpath,policy):
    rec={"path":"session.noq/"+relpath,"reason":policy.get("reason",""),"license_file":policy.get("license_file",""),
         "license_id":policy.get("license_id",""),"source_state":policy.get("source_state","REFERENCE_ONLY"),
         "extension":policy.get("media_extension",""),"sha256":"","line_fingerprints":[],
         "index_complete":False,"indexed_bytes":0,"total_bytes":0}
    try:
        h=hashlib.sha256()
        with open(path,"rb") as f:
            while True:
                chunk=f.read(1024*1024)
                if not chunk: break
                h.update(chunk)
        rec["sha256"]=h.hexdigest()
    except OSError: pass
    try:
        rec["total_bytes"]=os.path.getsize(path)
    except OSError:
        rec["total_bytes"]=0
    rec["indexed_bytes"]=min(rec["total_bytes"],4_000_000) if rec["total_bytes"] else 0
    rec["index_complete"]=bool(rec["total_bytes"] and rec["total_bytes"] <= 4_000_000)
    body=_source_prefix_text(path,4_000_000)
    if body:
        page=1
        for line_no,line in enumerate(body.splitlines(),1):
            if "\f" in line: page += line.count("\f")
            norm=re.sub(r"\s+"," ",line).strip()
            if len(norm)<12: continue
            rec["line_fingerprints"].append({"page_hint":page,"line":line_no,"sha256":hashlib.sha256(norm.encode("utf-8",errors="ignore")).hexdigest()})
            if len(rec["line_fingerprints"])>=10000: break
    try:
        with open(_reference_index_path(),"a",encoding="utf-8") as f: f.write(json.dumps(rec,sort_keys=True)+"\n")
    except OSError: pass

def generate_reference_only_record(path,relpath,policy):
    return ("User: Interpret this source-policy boundary.\n"
            f"Assistant: [REFERENCE_ONLY] path=session.noq/{relpath} extension={policy.get('media_extension','<none>')} reason={policy.get('reason','restricted')}. "
            "Its content was not ingested as training data. A structural/fingerprint reference may be retained so a future user-supplied excerpt can be recognized and credited.")

def iter_training_territory():
    """Yield (kind, absolute_path, relative_path) for every eligible boundary/item."""
    root = TRAINING_TERRITORY_ROOT
    if not os.path.isdir(root):
        return
    for current, dirnames, filenames in os.walk(root, topdown=True, followlinks=False):
        # Never traverse an excluded directory. Sorting makes snapshots stable.
        kept = []
        for dirname in sorted(dirnames):
            full = os.path.join(current, dirname)
            if not _training_path_excluded(full):
                kept.append(dirname)
        dirnames[:] = kept

        if os.path.realpath(current) != root and not _training_path_excluded(current):
            yield "folder", current, _training_relpath(current)

        for filename in sorted(filenames):
            full = os.path.join(current, filename)
            if not _training_path_excluded(full):
                yield "file", full, _training_relpath(full)


def generate_folder_boundary_record(path, relpath):
    """Represent directory structure even when no special folder meaning is mapped."""
    parent = os.path.dirname(relpath) or "."
    name = os.path.basename(relpath)
    suffix = Path(name).suffix.lower() or "<none>"
    return (
        "User: Interpret this training-territory folder boundary.\n"
        f"Assistant: [FOLDER_BOUNDARY] path=session.noq/{relpath} name={name} "
        f"suffix={suffix} parent=session.noq/{parent}. This establishes a structural "
        "boundary. Specialized meaning is defined only when map data supplies it."
    )


def generate_opaque_file_record(path, relpath):
    """Cover unsupported/binary objects structurally without pretending to decode them."""
    try:
        size = os.path.getsize(path)
        with open(path, "rb") as f:
            prefix = f.read(32).hex()
    except OSError as exc:
        size = -1
        prefix = f"unreadable:{type(exc).__name__}"
    suffix = Path(relpath).suffix.lower() or "<none>"
    parent = os.path.dirname(relpath) or "."
    return (
        "User: Interpret this training-territory file structurally.\n"
        f"Assistant: [FILE_OBJECT] path=session.noq/{relpath} extension={suffix} "
        f"bytes={size} parent=session.noq/{parent} prefix_hex={prefix}. "
        "The object is covered by the training map, but no unsupported binary "
        "decoder or specialized semantic meaning is invented from its extension alone."
    )

# Accelerate fallback (AItech.sh sets AITECH_ACCELERATE_FALLBACK=1)
USE_ACCELERATE_FALLBACK   = os.environ.get("AITECH_ACCELERATE_FALLBACK","0") == "1"
NATIVE_FALLBACK_EXIT_CODE = 42

def _scan_local_models(models_root=_MODELS_ROOT):
    """
    Return detected HuggingFace checkpoints plus engine compatibility.

    This engine loads with LlamaForCausalLM, so a checkpoint is COMPATIBLE only
    when config.json identifies the Llama architecture. Other checkpoints remain
    visible in the selector but are labelled rather than silently attempted.
    """
    found = []
    if not os.path.isdir(models_root):
        return found
    for entry in sorted(os.listdir(models_root)):
        full = os.path.join(models_root, entry)
        if not os.path.isdir(full):
            continue
        cfg_path = os.path.join(full, "config.json")
        if not os.path.exists(cfg_path):
            continue
        info = {"path": full, "name": entry,
                "hidden_size": "?", "num_layers": "?",
                "param_estimate": None, "size_label": "?",
                "compatibility": "UNKNOWN", "compat_reason": "config unreadable"}
        try:
            with open(cfg_path, "r", encoding="utf-8") as f:
                cfg = json.load(f)
            h  = cfg.get("hidden_size", cfg.get("n_embd", 0))
            l  = cfg.get("num_hidden_layers", cfg.get("n_layer", 0))
            v  = cfg.get("vocab_size", 50257)
            ff = cfg.get("intermediate_size", h * 4 if h else 0)
            model_type = str(cfg.get("model_type", "") or "").lower()
            architectures = [str(x) for x in cfg.get("architectures", [])]
            exact_llama = (
                model_type == "llama"
                or "LlamaForCausalLM" in architectures
            )
            if exact_llama:
                info["compatibility"] = "COMPATIBLE"
                info["compat_reason"] = "LlamaForCausalLM"
            else:
                detected = model_type or (architectures[0] if architectures else "unknown architecture")
                info["compatibility"] = "INCOMPATIBLE"
                info["compat_reason"] = detected
            if h and l:
                params = v * h + l * (4 * h * h + 3 * h * ff + 2 * h) + v * h
                info["param_estimate"] = params
                if params < 8_000_000:
                    info["size_label"] = f"{params/1e6:.1f}M"
                elif params < 1_000_000_000:
                    info["size_label"] = f"{params/1e6:.0f}M"
                else:
                    info["size_label"] = f"{params/1e9:.1f}B"
            info["hidden_size"] = h or "?"
            info["num_layers"]  = l or "?"
        except Exception as exc:
            info["compat_reason"] = type(exc).__name__
        found.append(info)
    return found

def _select_model_interactive(models):
    """
    Present detected models as a numbered list and return the selected MODEL_PATH.
    Returns None to start with a blank model slate.
    Defaults to the first model containing 'hf_base_model' in its name, or
    model index 0 if none found, pressing Enter accepts the default.
    """
    print("\n" + "="*60)
    print("  SESSION.NOQ MODEL SELECTOR")
    print("="*60)

    if not models:
        print("  No trained models found in session.noq/models/")
        print("  Starting with BLANK model slate.")
        print("="*60)
        return None

    # Find default: prefer hf_base_model, else first entry
    default_idx = 0
    for i, m in enumerate(models):
        if "hf_base_model" in m["name"] or "4m" in m["name"].lower():
            default_idx = i
            break

    for i, m in enumerate(models):
        marker = " [default]" if i == default_idx else ""
        params = f"  ~{m['size_label']}" if m["size_label"] != "?" else ""
        layers = f"  layers={m['num_layers']}" if m["num_layers"] != "?" else ""
        hidden = f"  hidden={m['hidden_size']}" if m["hidden_size"] != "?" else ""
        compat = (
            "[COMPATIBLE]"
            if m.get("compatibility") == "COMPATIBLE"
            else f"[{m.get('compatibility','UNKNOWN')}: {m.get('compat_reason','unknown')}]"
        )
        print(f"  {i+1}) {m['name']}{params}{hidden}{layers}  {compat}{marker}")

    blank_idx = len(models) + 1
    print(f"  {blank_idx}) BLANK — initialize new model from scratch")
    print("  B) BLANK — named/seeded new model")
    print("="*60)

    while True:
        try:
            raw = input(f"  Select model [1-{blank_idx}, B=blank, Enter={default_idx+1}]: ").strip()
        except (EOFError, KeyboardInterrupt):
            raw = ""
        if raw == "":
            choice = default_idx + 1
        elif raw.lower() == "b":
            # BLANK MODEL IDENTITY POLICY:
            # A deliberately-created blank model should have an identity before
            # any random weights exist.  Its human name controls the checkpoint
            # directory; its seed/ID controls deterministic initialization.
            # Keeping these separate means two models may share an architecture
            # and training corpus while remaining reproducibly distinct.
            while True:
                requested_name = input("  New model name: ").strip()
                safe_name = re.sub(r"[^A-Za-z0-9._-]+", "_", requested_name).strip("._-")
                if safe_name:
                    break
                print("  Enter a non-empty model name.")
            seed_raw = input("  Model random seed / ID [random]: ").strip()
            if seed_raw:
                try:
                    model_seed = int(seed_raw, 0)
                except ValueError:
                    # Textual IDs are valid too. Convert them deterministically
                    # rather than using Python hash(), whose salt changes.
                    import hashlib
                    model_seed = int.from_bytes(
                        hashlib.sha256(seed_raw.encode("utf-8")).digest()[:8],
                        "big"
                    ) & 0x7FFFFFFFFFFFFFFF
            else:
                model_seed = int.from_bytes(os.urandom(8), "big") & 0x7FFFFFFFFFFFFFFF
                seed_raw = str(model_seed)
            new_path = os.path.join(_MODELS_ROOT, safe_name)
            print(f"  [Model] Starting named BLANK model: {safe_name}")
            print(f"  [Model] Seed/ID: {seed_raw} -> deterministic seed {model_seed}")
            return {"path": new_path, "seed": model_seed, "seed_id": seed_raw,
                    "name": safe_name, "blank": True}
        else:
            try:
                choice = int(raw)
            except ValueError:
                print(f"  Enter a number between 1 and {blank_idx}, or B.")
                continue
        if isinstance(choice, int) and choice == blank_idx:
            print("  [Model] Starting BLANK model slate.")
            return {"path": os.path.join(_MODELS_ROOT, "hf_base_model"),
                    "seed": None, "seed_id": None, "name": "hf_base_model", "blank": True}
        if isinstance(choice, int) and 1 <= choice <= len(models):
            selected = models[choice - 1]
            if selected.get("compatibility") != "COMPATIBLE":
                print(
                    f"  [Model] {selected['name']} is not compatible with this Llama engine "
                    f"({selected.get('compat_reason','unknown architecture')})."
                )
                print("  Select a [COMPATIBLE] checkpoint or choose BLANK.")
                continue
            print(f"  [Model] Selected: {selected['name']} ({selected['size_label']})")
            return {"path": selected["path"], "seed": None, "seed_id": None,
                    "name": selected["name"], "blank": False}
        print(f"  Enter a number between 1 and {blank_idx}, or B.")

# Run the scanner and selector before loading anything
_detected_models = _scan_local_models(_MODELS_ROOT)
_selected_model  = _select_model_interactive(_detected_models)

# MODEL_PATH is the single source of truth for load and save throughout the session.
# B creates a named blank checkpoint target and carries its seed/ID forward until
# initialization. Existing-model selections intentionally do not reseed weights.
MODEL_PATH = _selected_model["path"] if _selected_model else os.path.join(_MODELS_ROOT, "hf_base_model")
MODEL_RANDOM_SEED = _selected_model.get("seed") if _selected_model else None
MODEL_SEED_ID = _selected_model.get("seed_id") if _selected_model else None

def _save_model_identity(model_dir):
    """Persist the user-visible model identity beside a named B checkpoint."""
    if MODEL_SEED_ID is None:
        return
    os.makedirs(model_dir, exist_ok=True)
    try:
        with open(os.path.join(model_dir, "aitech_model_identity.json"), "w", encoding="utf-8") as f:
            json.dump({
                "name": os.path.basename(model_dir),
                "seed_id": MODEL_SEED_ID,
                "random_seed": MODEL_RANDOM_SEED,
                "model_path": os.path.abspath(model_dir),
            }, f, indent=2, ensure_ascii=False)
    except OSError as exc:
        print(f"[!] Could not save model identity metadata: {exc}")

def _verify_chat_discoverable_checkpoint(model_dir):
    """Mirror the chat scanner's minimum requirement and confirm usable weights."""
    cfg = os.path.join(model_dir, "config.json")
    weight_files = ("model.safetensors", "pytorch_model.bin")
    weight_ok = any(os.path.isfile(os.path.join(model_dir, n)) for n in weight_files)
    if os.path.isfile(cfg) and weight_ok:
        print(f"[✓] Chat-discoverable checkpoint verified: {os.path.basename(model_dir)}")
        return True
    print(f"[!] Saved directory is not yet chat-discoverable: {model_dir}")
    print("    Expected config.json plus model.safetensors or pytorch_model.bin.")
    return False

# Modality Output Directories
# Derived from DATA_DIR so every path shares the Essential Directory Setup.
OUTPUT_DIR = os.path.join(DATA_DIR, "hex")          # Images / text-training bank
ALPHABET_DIR = os.path.join(DATA_DIR, "alphabet")  # Audio
HEXABET_DIR = os.path.join(DATA_DIR, "hexabet")    # Video
NUM_DIR = os.path.join(DATA_DIR, "num")            # Text
TRAIN_DIR = os.path.join(DATA_DIR, "text")

# --- GODDESS API SHARED ARCHITECTURE ---








def get_swap_stats():
    if not os.path.exists(SWAP_FILE): return 0, 0
    try:
        with open(SWAP_FILE, "r", encoding="utf-8") as f:
            content = f.read()
        return content.count("["), content.count("\n")
    except: return 0, 0

def get_orchestrator_queue():
    ledger = os.path.join(GPU_DIR, "predictions.txt")
    if not os.path.exists(ledger): return 0
    try:
        with open(ledger, "r", encoding="utf-8") as f:
            return sum(1 for line in f if ". " in line)
    except: return 0

def check_hud_clutch_status():
    cpu_ledger = os.path.join(CPU_DIR, "kqkkqq.txt")
    if not os.path.exists(cpu_ledger): return "ENGAGED (OK)"
    try:
        with open(cpu_ledger, "r", encoding="utf-8") as f:
            content = f.read()
        if "[axed]" in content: return "[AXED] SECURITY HALT ACTIVE"
        if "MANUAL CLUTCH" in content: return "MANUAL PATCH APPLIED"
    except: pass
    return "ENGAGED (OK)"

# Initialize structural directories
for d in [OUTPUT_DIR, ALPHABET_DIR, HEXABET_DIR, NUM_DIR, MEMORY_DIR, TRAIN_DIR, DGAPI_DIR, SYSTEM_DIR, DATAS_DIR, VIRTUAL_DIR, INTAKE_DIR, BOOKS_DIR, IMG_INTAKE_DIR, AUD_INTAKE_DIR, PROCESSED_DIR, GENERATED_INTAKE_DIR, PLUGINS_DIR, TOOLS_DIR, Instruments_DIR, CPU_DIR, GPU_DIR, NPU_DIR, GENTEXT_DIR, OVERFLOW_DIR,
          EXT_BOOKS_DIR, EXT_IMAGES_DIR, EXT_AUDIO_DIR, EXT_VIDEO_DIR, EXT_PROCESSED_DIR, EXT_OUTPUT_DIR,
          INT_BOOKS_DIR, INT_IMAGES_DIR, INT_AUDIO_DIR, INT_VIDEO_DIR, INT_PROCESSED_DIR, INT_INTAKE_DIR,
          SELF_TOOLS_DIR]:
    os.makedirs(d, exist_ok=True)

# Shared Files
CHAT_LOG = os.path.join(DATAS_DIR, "journal.txt")
CONF_LOG = os.path.join(SYSTEM_DIR, "confidence.json")
THEORY_JSON = os.path.join(SYSTEM_DIR, "theory_weights.json")
THEORY_TXT = os.path.join(SYSTEM_DIR, "theory_weights.txt")
RELIGION_TXT = os.path.join(VIRTUAL_DIR, "religion.txt")
PERSONA_TXT = os.path.join(VIRTUAL_DIR, "persona.txt")
CREATURES_TXT = os.path.join(VIRTUAL_DIR, "creatures.txt")
ENCYCLOPEDIA_TXT = os.path.join(VIRTUAL_DIR, "encyclopedia.txt")
OUTPUT_VOCAB_TXT = os.path.join(VIRTUAL_DIR, "output_vocabulary.txt")
DICTIONARY_TXT = os.path.join(DATAS_DIR, "dictionary.txt")
DEFINITIONS_TXT = os.path.join(DATAS_DIR, "definitions.txt")
THESAURUS_TXT = os.path.join(DATAS_DIR, "thesaurus.txt")
ALMANAC_TXT = os.path.join(DATAS_DIR, "almanac.txt")
FACTS_TXT = os.path.join(DATAS_DIR, "facts.txt")
DECISIONS_TXT = os.path.join(DATAS_DIR, "decisions.txt")
ERRORS_TXT = os.path.join(DATAS_DIR, "errors.txt")
ACTIVE_CONTEXT_TXT = os.path.join(DATAS_DIR, "active_context.txt")
EXPERIMENTAL_TXT = os.path.join(DATAS_DIR, "experimental.txt")
MEMORY_MANIFEST_JSON = os.path.join(SYSTEM_DIR, "memory_manifest.json")
MEMORY_SCHEMA_JSON = os.path.join(SYSTEM_DIR, "memory_schema.json")
# Compatibility aliases retained because imported training/chat helpers use
# both *_JSON/*_TXT and *_PATH spellings for the same canonical files.
MEMORY_SCHEMA_PATH = MEMORY_SCHEMA_JSON
MEMORY_WEIGHTS_TXT = os.path.join(MEMORY_DIR, "weights.txt")
MEMORY_WEIGHTS_PATH = MEMORY_WEIGHTS_TXT
AMDREAM_TXT = os.path.join(MEMORY_DIR, "amdream.txt")
IMAGES_TXT = os.path.join(MEMORY_DIR, "images.txt")
AUDIO_TXT = os.path.join(MEMORY_DIR, "audio.txt")
VIDEO_TXT = os.path.join(MEMORY_DIR, "video.txt")
TEXT_LOG_TXT = os.path.join(MEMORY_DIR, "text_logs.txt")
TRASH_XTX = os.path.join(MEMORY_DIR, "trash.xtx") # Unresolved mathematical entropy
# Trash-dirty event: writes into trash.xtx announce that unresolved entropy changed.
# v21 intentionally does NOT equate every write with an immediate WAKE pass.
# The PonderEngine applies a mode-dependent size-pressure policy:
#   IDLE NORMAL  -> actively hold trash near zero / non-growing
#   WAKE NORMAL  -> net-negative recycling pressure
#   BE           -> accumulation is permitted
#   WAKE:QWEN    -> complexity-dependent increase / hold / decrease
TRASH_WAKE_EVENT = threading.Event()
TRASH_WAKE_REASON = deque(maxlen=32)
# NOQ_DIR is established by Essential Directory Setup above.
TEXTART = os.path.join(NOQ_DIR, "textart.txt")
CHATART = os.path.join(NOQ_DIR, "chatart.txt")
ASCIIART_TXT = os.path.join(NOQ_DIR, "asciiart.txt")
# Cache / hardware-routing paths
# L1/L2/L3 are reserved for hardware-inspired runtime state.
# IR1/IR2/IR3 are transient input interpretation registers.
L3_CPU = Path(NOQ_DIR) / "dgapi" / "cpu"
L2_NPU = Path(NOQ_DIR) / "dgapi" / "npu"
L1_GPU = Path(NOQ_DIR) / "dgapi" / "gpu"

for _cache_dir in (L1_GPU, L2_NPU, L3_CPU):
    _cache_dir.mkdir(parents=True, exist_ok=True)

def _daemon_runtime_active():
    """Best-effort signal; retained cache files may outlive an active daemon."""
    try:
        if daemon_thread is not None and daemon_thread.is_alive():
            return True
    except Exception:
        pass
    return str(globals().get("daemon_status", "IDLE")).strip().upper() not in {
        "", "IDLE", "STOPPED", "OFF", "INACTIVE"
    }

def _hardware_context_relevant(text):
    """Use transient hardware state only when current work actually needs it."""
    low = str(text or "").lower()
    terms = (
        "l1", "l2", "l3", "gpu", "npu", "cpu", "cache", "ledger",
        "prediction", "queue", "daemon", "orchestrator", "scheduler",
        "training", "inference", "device", "hardware", "clutch", "halt",
        "route", "routing"
    )
    return any(term in low for term in terms)

def check_internal_cache_state(query_text="", max_chars=1200):
    """
    Read bounded L1/L2/L3 state only when relevant.
    ACTIVE is current operational context; INACTIVE_RETAINED is last-known/stale-capable state.
    """
    if not _hardware_context_relevant(query_text):
        return ""

    state = "ACTIVE" if _daemon_runtime_active() else "INACTIVE_RETAINED"
    sections = [f"[INTERNAL HARDWARE CACHE STATE state={state}]"]

    ledger = L1_GPU / "predictions.txt"
    if ledger.exists():
        try:
            raw = ledger.read_text(encoding="utf-8", errors="ignore").strip()
            if raw:
                sections.append("[L1_GPU predictions.txt]\n" + raw[:700])
        except OSError:
            pass

    try:
        queued = sorted(p.name for p in L2_NPU.iterdir() if p.is_file())[:12]
        if queued:
            sections.append("[L2_NPU queued files]\n" + "\n".join(queued))
    except OSError:
        pass

    clutch = L3_CPU / "kqkkqq.txt"
    if clutch.exists():
        try:
            raw = clutch.read_text(encoding="utf-8", errors="ignore").strip()
            if raw:
                sections.append("[L3_CPU clutch]\n" + raw[-350:])
        except OSError:
            pass

    sections.append(
        "ACTIVE means operational state may be current. "
        "INACTIVE_RETAINED means useful retained state may be stale. "
        "IR1/IR2/IR3 are separate transient input registers."
    )
    sections.append("[/INTERNAL HARDWARE CACHE STATE]")
    return "\n".join(sections)[:max_chars]

def build_input_register_state(text):
    """Build transient IR1 exact-character, IR2 local-text, and IR3 interpretation state."""
    raw = str(text or "")
    char = raw[-1] if raw else " "
    local = raw[-2:] if len(raw) >= 2 else raw.ljust(2, " ")

    try:
        code = ord(char)
        ir1 = f"CHAR={repr(char)}|HEX={hex(code)}|BIN={format(code, '08b')}|DEC={code}"
    except Exception:
        ir1 = f"CHAR={repr(char)}"

    stripped = raw.strip()
    symbolic = bool(re.search(
        r"(?:0x[0-9a-fA-F]+|\d+\s*[-+*/%=<>^]\s*\d+|[()[\]{}]|==|!=|<=|>=)",
        stripped
    ))
    math_request = bool(re.search(
        r"\b(calculate|compute|solve|sum|product|divide|multiply|equation|ratio|percent|hex|binary|decimal|coordinate)\b",
        stripped, re.I
    ))
    sentence_like = bool(re.match(r"^[A-Z]", stripped)) and bool(
        re.search(r"[.!?]['\")\]]?$", stripped)
    )

    if symbolic or math_request:
        mode = "CALC" if math_request or re.search(r"\d+\s*[-+*/%=]\s*\d+", stripped) else "THEORY"
    elif sentence_like:
        mode = "TEXT"
    elif stripped and re.search(r"[^A-Za-z0-9\s.,!?'\-]", stripped):
        mode = "THEORY"
    else:
        mode = "TEXT"

    return (
        f"[IR1:{ir1}]\n"
        f"[IR2:{local}]\n"
        f"[IR3:MODE={mode}|STATUS=PROVISIONAL]"
    )

def classify_linguistic_form(text):
    """Classify current form without treating form as proof of desired response style."""
    value = str(text or "").strip()
    if not value:
        return "NOISE"
    if re.search(r"(?:0x[0-9a-fA-F]+|\d+\s*[-+*/%=<>^]\s*\d+|[{}\[\]();])", value):
        return "SYMBOLIC"
    words = re.findall(r"[A-Za-z]+(?:'[A-Za-z]+)?", value)
    if not words:
        return "NOISE"
    if re.match(r"^[A-Z]", value) and re.search(r"[.!?]['\")\]]?$", value):
        return "PROPER_SENTENCE"
    if len(words) >= 3:
        return "SENTENCE_LIKE"
    return "PHRASE"

def estimate_school_complexity(text):
    """
    Runtime prior only: FOUNDATIONAL, MIDDLE, or OPEN_ADVANCED.
    This organizes reasoning and is not a judgement of the user.
    """
    value = str(text or "").strip()
    words = re.findall(r"[A-Za-z]+", value)
    if not words:
        return "OPEN_ADVANCED" if re.search(r"[=<>*/^{}\[\]]", value) else "FOUNDATIONAL"

    avg_len = sum(len(w) for w in words) / max(1, len(words))
    clauses = len(re.findall(
        r"[,;:]|\b(?:because|although|however|therefore|whereas|which|while)\b",
        value, re.I
    ))
    symbols = len(re.findall(r"[=<>*/^{}\[\]]", value))
    specialist = len(re.findall(
        r"\b(?:derive|recursive|recursion|algorithm|hypothesis|coefficient|variable|"
        r"photosynthesis|ecosystem|constitutional|metaphor|symbolism|probability|"
        r"function|compiler|syntax|theoretical|dimensional|epistemic)\b",
        value, re.I
    ))

    score = (
        (1 if avg_len >= 5.2 else 0)
        + (1 if clauses >= 2 else 0)
        + (1 if len(words) >= 28 else 0)
        + (1 if symbols >= 2 else 0)
        + min(2, specialist)
    )
    if score <= 1:
        return "FOUNDATIONAL"
    if score <= 3:
        return "MIDDLE"
    return "OPEN_ADVANCED"

def build_interpretation_scaffold(text):
    """Create a small six-state-friendly linguistic and developmental runtime scaffold."""
    return (
        "[INTERPRETATION_SCAFFOLD]\n"
        f"LINGUISTIC_FORM={classify_linguistic_form(text)}\n"
        f"COMPLEXITY_BAND={estimate_school_complexity(text)}\n"
        "STYLE_RULE=Input form is evidence about desired response form, not a universal command. "
        "The opposite or an additional rule may also apply; use task demands, local examples, "
        "explicit preference, and six-state reasoning.\n"
        "COMPLEXITY_RULE=When useful, decompose mixed material into foundational, middle, "
        "and open/advanced reasoning layers.\n"
        "[/INTERPRETATION_SCAFFOLD]"
    )

def process_autonomic_cache_routing(generated_text: str):
    """
    Scans the model's output stream for cache routing tags.
    Allows the model to self-regulate by writing directly to L2 or L3 mid-generation.
    """
    # 1. Check if model wants to stage a thought in L2 (NPU) for sorting
    l2_matches = re.findall(r"<L2_ROUTE>(.*?)</L2_ROUTE>", generated_text, re.DOTALL)
    for thought in l2_matches:
        if thought.strip():
            filename = L2_NPU / f"self_reflection_{int(time.time()*1000)}.txt"
            filename.write_text(thought.strip(), encoding="utf-8")
            print(f"\n\033[1;35m[🧠 Subconscious Routed {len(thought)} chars to L2 NPU for sorting]\033[0m")
            
    # 2. Check if model is intentionally pulling the L3 (CPU) Clutch to halt
    if "<L3_HALT>" in generated_text:
        clutch_file = L3_CPU / "kqkkqq.txt"
        clutch_file.write_text("[axed]\nMODEL SELF-INVOKED HALT: Cognitive overload / Morning Coffee break requested.", encoding="utf-8")
        print("\n\033[1;31m[⚙️ Model engaged L3 CPU Clutch. Entering forced resting state.]\033[0m")

    # 3. Clean the tags out of the final string so the user just sees natural conversation
    cleaned_text = re.sub(r"<L2_ROUTE>.*?</L2_ROUTE>", "", generated_text, flags=re.DOTALL)
    cleaned_text = cleaned_text.replace("<L3_HALT>", "")
    
    return cleaned_text.strip()

def play_ascii_video(frames):
    for frame in frames:
        update_gui_ascii(frame)
        time.sleep(0.1) # 10 FPS

def update_gui_ascii(img_obj, cols=60, rows=10):
    """
    Converts a PIL Image to ASCII and pushes it to the GUI.sh canvas.
    Terminal characters are roughly twice as tall as they are wide, 
    so we adjust the resize ratio to prevent severe stretching.
    """
    try:
        # Standard ASCII density palette (dark to light)
        ascii_chars = [" ", ".", ":", "-", "=", "+", "*", "#", "%", "@"]
        
        # Resize image to target dimensions. 
        # We stretch the width slightly because terminal fonts are tall.
        resized = img_obj.resize((cols, rows)).convert("L")
        pixels = list(resized.getdata())
        
        ascii_str = ""
        for i, pixel_value in enumerate(pixels):
            # Map the 0-255 grayscale value to the 0-9 ascii palette
            palette_idx = int((pixel_value / 255.0) * (len(ascii_chars) - 1))
            ascii_str += ascii_chars[palette_idx]
            
            # Wrap to the next line
            if (i + 1) % cols == 0:
                ascii_str += "\n"
                
        os.makedirs(NOQ_DIR, exist_ok=True)
        with open(ASCIIART_TXT, "w", encoding="utf-8") as f:
            f.write(ascii_str)
            
    except Exception as e:
        pass # Fail silently so terminal loop is not broken

def update_gui_chat(role, text, max_lines=50):
    """Appends to chatart.txt and truncates old lines to maintain performance."""
    os.makedirs(NOQ_DIR, exist_ok=True)
    try:
        lines = []
        if os.path.exists(CHATART):
            with open(CHATART, "r", encoding="utf-8") as f:
                lines = f.readlines()
                
        # Clean text to prevent multi-line breaks from breaking the UI layout
        clean_text = text.replace('\n', ' | ')
        lines.append(f"[{role}] {clean_text}\n")
        
        if len(lines) > max_lines:
            lines = lines[-max_lines:]
            
        with open(CHATART, "w", encoding="utf-8") as f:
            f.writelines(lines)
    except Exception:
        pass

def write_text_view(name, title, *lines):
    """
    Writes a named central GUI view to textart.txt.

    WHY:
    BE/AUTO text generation needs to publish generated text into the GUI's
    central region. This helper belongs inside this generated runtime; the
    similarly named helper used by other generated scripts is not in this
    Python process's namespace.

    CONTRACT:
    GUI.sh parses [VIEW:name] ... [/VIEW] blocks. This intentionally rewrites
    the central-view file; the next telemetry update may replace it with the
    normal command/stats views.
    """
    os.makedirs(NOQ_DIR, exist_ok=True)
    try:
        with open(TEXTART, "w", encoding="utf-8") as f:
            f.write(f"[VIEW:{name}] {title}\n")
            for line in lines:
                f.write(str(line) + "\n")
            f.write("[/VIEW]\n")
    except Exception as exc:
        update_gui_chat("SYS", f"textart view write failed: {exc}")

def write_progress(pct, label=""):
    """
    Append a GUI progress marker without replacing the current named view.

    WHY:
    Training mode emits incremental progress independently of the chat HUD.
    This helper intentionally mirrors the display protocol used by the other
    generated engines, but must live in this Python payload's own namespace.
    """
    try:
        os.makedirs(NOQ_DIR, exist_ok=True)
        with open(TEXTART, "a", encoding="utf-8") as f:
            f.write(f"[PROGRESS:{pct}] {label}\n")
    except OSError as exc:
        update_gui_chat("SYS", f"progress write failed: {exc}")

def write_art(*lines):
    """
    Publish ASCII/status art for this generated Llama runtime.

    MERGE/OWNERSHIP NOTE:
    The outer AItech Bash generator has a shell function with the same name,
    but generated Python children do not inherit shell functions. Training and
    chat modes therefore keep their display-protocol writers locally. Future
    merges must preserve write_art(), write_text_view(), and write_progress()
    together whenever this runtime calls the ASCII/TEXTART display protocol.
    """
    try:
        os.makedirs(NOQ_DIR, exist_ok=True)
        with open(ASCIIART_TXT, "w", encoding="utf-8") as f:
            f.write("\n".join(str(line) for line in lines) + "\n")
    except OSError as exc:
        update_gui_chat("SYS", f"asciiart write failed: {exc}")

def update_gui_stats(progress_val, label, sys_msg=""):
    """
    Overwrite textart.txt with normal status plus semantic memory I/O audit.

    STATS CONTRACT:
    READING and STORING show the most recent named-memory operation, what kind
    of information was involved, and why that file was the appropriate store.
    """
    global gui_telemetry_active, gui_progress_value, gui_progress_label, gui_system_message

    gui_progress_value = progress_val
    gui_progress_label = label
    gui_system_message = sys_msg

    os.makedirs(NOQ_DIR, exist_ok=True)
    content = (
        f"[VIEW:commands] COMMANDS\n"
        f"Commands: storeit, analyze [seconds], wake, cnsl, weights rebuild | be, ce, auto, eb, ec, o, stop, go, m [minutes]\n"
        f"Economies: point, sp, si, ma, ne, n, -n, y, -y, hm, -hm, -c [num], c [num]\n"
        f"Intake: Drop files into dgapi/intake/{{books, images, audio}}\n"
        f"GUI: 'gui: telemetry' hardware HUD | 'gui: selftools' self-tools pane | Headset: spkr -u/-d inputs, mic -u/-d output\n"
        f"Modes: prog | stan | train base — all run in this terminal, input box stays pinned\n"
        f"[/VIEW]\n"
        f"[VIEW:stats] STATS\n"
        f"System: {sys_msg}\n"
        f"READING: {gui_last_memory_read}\n"
        f"STORING: {gui_last_memory_store}\n"
        f"[/VIEW]\n"
        f"[PROGRESS:{progress_val}] {label}\n"
    )

    if gui_selftools_active:
        try:
            _tools = _self_tool_names()
        except Exception:
            _tools = []
        _lines = []
        for _t in _tools:
            try:
                _m = _self_tool_meta(_t)
            except Exception:
                _m = {"mode": "?", "description": ""}
            _how = _m.get("keyword", "") if str(_m.get("mode")) == "mode" else _m.get("mode", "")
            _lines.append(f"  {_t} [{_how}] {_m.get('description','')}".rstrip())
        content += (
            f"[VIEW:selftools] SELF-TOOLS\n"
            f"Mode: {current_mode}\n"
            f"Last: {gui_self_tool_last}\n"
            + ("\n".join(_lines) + "\n" if _lines else "  (no self-tools present)\n")
            + ("Recent: " + " | ".join(gui_self_tool_history[-3:]) + "\n" if gui_self_tool_history else "")
            + f"[/VIEW]\n"
        )

    if gui_telemetry_active:
        cpu_load = f"{psutil.cpu_percent()}%" if PSUTIL else "N/A"
        ram_load = f"{psutil.virtual_memory().percent}%" if PSUTIL else "N/A"
        sw_tok, sw_sec = get_swap_stats()
        orch_q = get_orchestrator_queue()
        clutch = check_hud_clutch_status()

        content += (
            f"[VIEW:telemetry] TELEMETRY HUD\n"
            f"CPU Load: {cpu_load} | Host RAM: {ram_load}\n"
            f"SMC Pager: {sw_tok} Tokens paged out across {sw_sec} disk sectors\n"
            f"Orchestrator: {orch_q} sequenced files pending in GPU queue\n"
            f"CPU Clutch: {clutch}\n"
            f"[/VIEW]\n"
        )

    try:
        with open(TEXTART, "w", encoding="utf-8") as f:
            f.write(content)
    except Exception:
        pass

def scan_plugins():
    """
    Build a plain-text reference note describing detected plugin tools.
    DIRECTION: this is discovery/documentation only; execution policy remains
    separate so adding a plugin cannot silently grant it authority.
    """
    registry = "# Plugin Notes — registry of detected .code and .xtx tools\n\n"
    registry += "Detected tools may be referenced by later AItech/GoddessMatrix layers.\n\n"

    for category, path in [("TOOLS", TOOLS_DIR), ("Instruments", Instruments_DIR),
                           ("SELF-TOOLS", SELF_TOOLS_DIR)]:
        registry += f"## {category}\n"
        count = 0
        if os.path.exists(path):
            for filename in sorted(os.listdir(path)):
                if filename.endswith(".code"):
                    registry += f"- {filename} (Executable Logic)\n"
                    base = filename.replace("play", "").replace(".code", "")
                    xtx_file = f"{base}.xtx"
                    if os.path.exists(os.path.join(path, xtx_file)):
                        registry += f"  > Linked Data File: {xtx_file}\n"
                    count += 1
        if count == 0: registry += "  (None detected)\n"

    try:
        with open(NOTES_XTX, "w", encoding="utf-8") as f: f.write(registry)
    except OSError: pass

def execute_plugin(plugin_name, args="", timeout=30):
    """Locates and executes a .code plugin, returning its standard output.

    timeout defaults to the original 30-second failsafe, so every existing
    caller behaves exactly as it did. Self-tools may declare a longer budget in
    their .xtx sidecar for work that legitimately takes longer than a chat turn.

    AutoKernel source guard:
    A same-user executable cannot be made an OS-level sandbox portably from
    Python alone. During plugin execution we therefore make AUTOKERNEL_PATH
    read-only, advertise it as protected, and retain an exact in-memory snapshot.
    If a plugin nevertheless deletes or changes that file, the original bytes
    and permissions are restored before control returns to AItech.
    """
    target_file = f"{plugin_name}.code"
    plugin_path = None

    # Search the scanned registries. self-tools is appended, so tools/ and
    # Instruments/ keep priority and every existing lookup resolves as before.
    for p_dir in [TOOLS_DIR, Instruments_DIR, SELF_TOOLS_DIR]:
        candidate = os.path.join(p_dir, target_file)
        if os.path.exists(candidate):
            plugin_path = candidate
            break

    if not plugin_path:
        return f"[Plugin Error] '{plugin_name}' not found in tools or Instruments."

    protected_path = os.environ.get("AUTOKERNEL_PATH", "").strip()
    protected_bytes = None
    protected_mode = None
    guard_notes = []
    final_res = ""

    try:
        if protected_path and os.path.isfile(protected_path):
            try:
                with open(protected_path, "rb") as protected_file:
                    protected_bytes = protected_file.read()
                protected_mode = os.stat(protected_path).st_mode
                os.chmod(protected_path, protected_mode & ~0o222)
            except Exception as guard_error:
                guard_notes.append(f"[AutoKernel Guard] Could not arm read-only snapshot: {guard_error}")

        os.chmod(plugin_path, 0o755)

        cmd = [plugin_path]
        if args:
            cmd.extend(args.split())

        sys.stdout.write(f"\n\033[1;35m[Plugin Executor] Firing hardware logic: {plugin_name}...\033[0m\n")
        update_gui_chat("SYS", f"Executing plugin: {plugin_name}")

        plugin_env = os.environ.copy()
        if protected_path:
            plugin_env["AUTOKERNEL_PROTECTED_PATH"] = protected_path
            plugin_env["AUTOKERNEL_SOURCE_MUTATION_ALLOWED"] = "0"

        result = subprocess.run(
            cmd, capture_output=True, text=True, timeout=timeout, env=plugin_env
        )

        output = result.stdout.strip()
        err = result.stderr.strip()

        if output: final_res += f"Output:\n{output}\n"
        if err: final_res += f"Errors:\n{err}\n"
        if not final_res: final_res = "[Executed successfully with no output.]"

    except Exception as e:
        final_res = f"[Plugin Error] Hardware failure on {plugin_name}: {e}"

    finally:
        if protected_path and protected_bytes is not None:
            try:
                changed = True
                try:
                    with open(protected_path, "rb") as protected_file:
                        changed = protected_file.read() != protected_bytes
                except Exception:
                    changed = True

                if changed:
                    parent = os.path.dirname(protected_path) or "."
                    os.makedirs(parent, exist_ok=True)
                    with open(protected_path, "wb") as protected_file:
                        protected_file.write(protected_bytes)
                    guard_notes.append(
                        "[AutoKernel Guard] Plugin attempted to alter AutoKernel.sh; "
                        "the original source was restored."
                    )

                if protected_mode is not None:
                    os.chmod(protected_path, protected_mode & 0o7777)
            except Exception as guard_error:
                guard_notes.append(f"[AutoKernel Guard] Restore warning: {guard_error}")

    if guard_notes:
        final_res = final_res.rstrip() + "\n" + "\n".join(guard_notes)
    return final_res

# ── SEMANTIC MEMORY I/O ──────────────────────────────────────────────────────
# Training teaches these distinctions during model generation. Runtime uses the
# same schema after generation so real experience can reinforce/refine them.
try:
    with open(MEMORY_SCHEMA_JSON, "r", encoding="utf-8") as f:
        MEMORY_SEMANTICS = json.load(f).get("files", {})
except Exception:
    MEMORY_SEMANTICS = {}

def get_semantic_schema_prompt():
    """
    Generates XML instructions and the full semantic taxonomy for prompts.
    Schema (named) files are listed first and take priority.
    Gentext (dynamic) stores are listed after — they exist and can be written
    to, but the named schema files should be preferred for established content.
    """
    if not MEMORY_SEMANTICS: return ""
    schema_str = " | ".join([f"{f} ({s.get('role')})" for f, s in MEMORY_SEMANTICS.items()])
    base = (
        f"You have write access to semantic memory. To store data, use XML: "
        f"<file path=\"session.noq/dgapi/datas/filename.txt\">data</file>. "
        f"Available Stores / PRIORITY STORES (use these first): {schema_str}"
    )
    # Append gentext dynamic stores if any exist
    gentext_ext = _get_gentext_schema_prompt_str()
    return base + gentext_ext

def _get_gentext_schema_prompt_str():
    """Build the gentext portion of the schema prompt from live gentext_schema.json."""
    schema = _load_gentext_schema_safe()
    if not schema.get("files"):
        return (
            " | DYNAMIC STORES (gentext/ — invent a descriptive name to create): "
            "session.noq/dgapi/gentext/<new_name>.txt"
        )
    lines = []
    for fname, entry in sorted(schema["files"].items(),
                                key=lambda kv: kv[1].get("write_count", 0),
                                reverse=True):
        role    = entry.get("role", "GENTEXT")
        accepts = entry.get("accepts", [])
        top_kw  = ", ".join(accepts[:5]) if accepts else "evolving"
        lines.append(f"session.noq/dgapi/gentext/{fname} [{role}] top-kw: {top_kw}")
    lines.append("session.noq/dgapi/gentext/<new_name>.txt [NEW — invent descriptive name]")
    return " | DYNAMIC STORES (secondary, write if relevant): " + " ; ".join(lines)

def memory_semantics(path):
    return MEMORY_SEMANTICS.get(os.path.basename(str(path)).lower(), {})

# Compatibility names retained for imported training/decay helpers.
# The consolidated runtime uses memory_semantics() as the canonical schema
# lookup, while the older multimodal training path expects semantic_spec()
# and semantic_prefix().  Keep all three names pointed at the same live
# MEMORY_SEMANTICS dictionary so chat, training, and decay cannot drift.
def semantic_spec(path_or_name):
    return memory_semantics(path_or_name)

def semantic_prefix(path_or_name):
    spec = semantic_spec(path_or_name)
    if not spec:
        return ""
    return (
        f"[MEMORY_ROLE:{spec.get('role', 'UNCLASSIFIED')}] "
        f"[MEMORY_PURPOSE:{spec.get('purpose', '')}] "
    )

def record_memory_io(action, path, what, why, refresh=True):
    global gui_last_memory_read, gui_last_memory_store
    filename = os.path.basename(str(path))
    message = f"{filename} | {what} | WHY: {why}"

    if action == "read":
        gui_last_memory_read = message
    else:
        gui_last_memory_store = message

    if refresh:
        update_gui_stats(gui_progress_value, gui_progress_label, gui_system_message)

def read_memory_file(path, what=None, why=None, refresh=True):
    spec = memory_semantics(path)
    role = spec.get("role", "UNCLASSIFIED")
    purpose = spec.get("purpose", "explicitly requested file read")
    what = what or role
    why = why or purpose

    with open(path, "r", encoding="utf-8", errors="ignore") as f:
        content = f.read()

    record_memory_io("read", path, what, why, refresh=refresh)

    # Reads reinforce importance more gently than writes.
    if os.path.basename(str(path)) != os.path.basename(MEMORY_WEIGHTS_TXT):
        update_memory_weights(path, content, multiplier=0.10, reason=what)

    return content

def _log_write_to_ledger(file_path, content, source="chat_engine"):
    """
    Record a semantic file write in the shared collision ledger.

    The orchestrator reads this ledger and compares concurrent writes from
    both engines. The training model (this engine) is always ground truth —
    if the orchestrator wrote a conflicting value, Qwen autocorrects it to
    show the training model's term with the orchestrator's term in parentheses.

    Ledger entries are pruned automatically by the orchestrator; this function
    only appends. Thread safety is provided by a simple try/except on the
    JSON load — last writer wins on the file itself, which is acceptable for
    a low-frequency audit log.
    """
    import hashlib
    entry = {
        "file":         str(file_path),
        "content_head": content[:300],
        "content_hash": hashlib.md5(
            content.encode("utf-8", errors="ignore")
        ).hexdigest()[:12],
        "source":       source,
        "timestamp":    time.time(),
        "resolved":     False,
    }
    try:
        existing = []
        if os.path.exists(COLLISION_LEDGER):
            with open(COLLISION_LEDGER, "r", encoding="utf-8") as f:
                existing = json.load(f)
        # Prune entries older than 60 seconds to keep the ledger small
        cutoff = time.time() - 60.0
        existing = [e for e in existing if e.get("timestamp", 0) > cutoff]
        existing.append(entry)
        tmp = COLLISION_LEDGER + ".chat_tmp"
        os.makedirs(os.path.dirname(COLLISION_LEDGER), exist_ok=True)
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(existing, f)
        os.replace(tmp, COLLISION_LEDGER)
    except Exception:
        pass  # never block a write for a ledger failure


def append_memory_file(path, text, what=None, why=None, refresh=True):
    """
    Append only when the caller identifies what is being stored and why.

    CONTRACT:
    This helper does not invent a destination. The caller must already have
    selected the semantically correct named file.
    """
    spec = memory_semantics(path)
    role = spec.get("role", "UNCLASSIFIED")
    purpose = spec.get("purpose", "explicitly selected destination")
    what = what or role
    why = why or purpose

    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "a", encoding="utf-8") as f:
        f.write(text)

    record_memory_io("store", path, what, why, refresh=refresh)

    # Semantic token importance is maintained alongside ordinary named memory.
    if os.path.basename(str(path)) != os.path.basename(MEMORY_WEIGHTS_TXT):
        update_memory_weights(path, text, multiplier=1.0, reason=what)

    # Log this write to the shared collision ledger so the orchestrator can
    # compare it against concurrent writes from the cloud agent loop.
    # This engine is always ground truth — the orchestrator defers to us.
    _log_write_to_ledger(path, text, source="chat_engine")

    # ENTROPY PRESSURE CONTRACT:
    # A trash write marks unresolved entropy as dirty, but the active operating
    # mode decides whether that entropy should immediately shrink, be held, or
    # be allowed to accumulate. This preserves trash.xtx as a useful signal of
    # unresolved cognitive load rather than treating it as a conventional bin.
    if os.path.basename(str(path)).lower() == os.path.basename(TRASH_XTX).lower():
        try:
            TRASH_WAKE_REASON.append(what or "trash routing")
            TRASH_WAKE_EVENT.set()
            update_gui_chat("SYS", "trash.xtx changed -> entropy pressure update")
        except Exception:
            pass

def _tokenize_weight_words(text):
    """
    Convert memory text into normalized word tokens for the local importance ledger.

    WHY:
    weights.txt is not model weights. It is a human-readable semantic ledger that
    records how frequently/strongly words occur inside each named memory store.
    """
    return re.findall(r"[A-Za-z0-9_'-]+", text.lower())


def _load_weight_ledger():
    ledger = {}
    current = None

    if not os.path.exists(MEMORY_WEIGHTS_TXT):
        return ledger

    try:
        with open(MEMORY_WEIGHTS_TXT, "r", encoding="utf-8", errors="ignore") as f:
            for raw in f:
                line = raw.strip()
                if not line:
                    continue
                if line.startswith("[") and line.endswith("]"):
                    current = line[1:-1]
                    ledger.setdefault(current, {})
                    continue
                if current and "\t" in line:
                    word, value = line.split("\t", 1)
                    try:
                        ledger[current][word] = float(value)
                    except ValueError:
                        # A non-numeric value is a STATE MARKER, not a weight.
                        # <computed> marks a sheared entry: settled, nothing left
                        # to solve for. Preserve it verbatim rather than dropping
                        # the line, or the marker would vanish on the next save.
                        ledger[current][word] = value.strip()
    except Exception:
        pass

    return ledger


def _save_weight_ledger(ledger):
    """
    Rewrite weights.txt deterministically so each memory file has its own header.
    Uses a thread-safe unique temp file to prevent race conditions.

    Format:
      [dictionary.txt]
      a<TAB>1
      b<TAB>2
    """
    tmp = f"{MEMORY_WEIGHTS_TXT}.{threading.get_ident()}.tmp"
    os.makedirs(os.path.dirname(MEMORY_WEIGHTS_TXT), exist_ok=True)
    with open(tmp, "w", encoding="utf-8") as f:
        f.write(
            "# AItech localized semantic token-importance ledger\n"
            "# Each section corresponds to one named memory file.\n"
            "# Values are local importance weights, not neural-network parameters.\n\n"
        )
        for filename in sorted(ledger.keys()):
            f.write(f"[{filename}]\n")
            items = sorted(ledger[filename].items(), key=_ledger_sort_key)
            for word, value in items:
                if isinstance(value, str):
                    value_text = value          # state marker, e.g. <computed>
                elif float(value).is_integer():
                    value_text = str(int(value))
                else:
                    value_text = f"{value:.4f}".rstrip("0").rstrip(".")
                f.write(f"{word}\t{value_text}\n")
            f.write("\n")

    os.replace(tmp, MEMORY_WEIGHTS_TXT)


# ── COMPUTATION-BASED AGING ───────────────────────────────────────────────────
# Age here is measured in COMPUTATIONS, not in wall-clock time.
#
# One computation is one user prompt processed through the terminal front end.
# Counting in computations rather than dates means age describes how much
# thinking has happened since a thing was written, which is what actually
# matters to a model deciding whether something is still current. It is also
# stable across timezone changes, DST, clock skew, and long idle periods: a
# machine left off for a month has aged nothing, because it processed nothing.
#
# A creation DATE is still recorded per file as a starting reference, so
# absolute time stays recoverable when a human needs it.
#
# All of this lives in weights.txt, which already holds per-file token
# importance. The new sections are @-prefixed so they can never collide with a
# memory filename, and each holds one flat float per key, which is exactly what
# the existing two-column parser expects. No semantic memory file is touched.
#
#   [@computations]  now = current tick, genesis = epoch seconds when counting began
#   [@born]          tick at which a file, entry or token was first seen
#   [@borndate]      epoch-second creation reference (file level only)
#   [@seen]          tick of last access
#   [@uses]          how many times touched
#
# Key shapes:  facts.txt              a memory file
#              facts.txt::cheesecake  a token inside that file
#              facts.txt::#a1b2c3d4   an entry inside that file (content hash)
COMPUTATION_COUNTER_PATH = os.path.join(SYSTEM_DIR, "computations.txt")
AGE_META_SECTION = "@computations"
AGE_BORN_SECTION = "@born"
AGE_DATE_SECTION = "@borndate"
AGE_SEEN_SECTION = "@seen"
AGE_USES_SECTION = "@uses"
AGE_SECTIONS = (AGE_META_SECTION, AGE_BORN_SECTION, AGE_DATE_SECTION,
                AGE_SEEN_SECTION, AGE_USES_SECTION)


def computation_now():
    """Current computation tick. 0 before the first prompt is processed."""
    try:
        with open(COMPUTATION_COUNTER_PATH, "r", encoding="utf-8", errors="ignore") as f:
            for line in f:
                line = line.strip()
                if line and not line.startswith("#"):
                    return int(float(line.split()[0]))
    except Exception:
        pass
    return 0


def computation_tick():
    """Advance the clock by one. Called once per user prompt, by the front end."""
    n = computation_now() + 1
    try:
        os.makedirs(os.path.dirname(COMPUTATION_COUNTER_PATH), exist_ok=True)
        tmp = f"{COMPUTATION_COUNTER_PATH}.{os.getpid()}.{threading.get_ident()}.tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            f.write(f"{n}\n")
            f.write("# AItech computation counter.\n")
            f.write("# One computation = one user prompt processed through the terminal front end.\n")
            f.write("# Memory age in weights.txt is measured against this counter, not against dates.\n")
        os.replace(tmp, COMPUTATION_COUNTER_PATH)
    except Exception:
        return n
    return n


def entry_key(text):
    """Stable identity for one memory entry, used as filename::#hash."""
    import hashlib
    digest = hashlib.md5((text or "").strip().encode("utf-8", errors="ignore")).hexdigest()
    return "#" + digest[:12]


def _age_key(filename, key=None):
    return filename if key is None else f"{filename}::{key}"


def _ledger_sort_key(kv):
    """Numeric weights first by descending value; state markers after, by name."""
    value = kv[1]
    if isinstance(value, str):
        return (1, 0.0, kv[0])
    return (0, -float(value), kv[0])


# ── SHEARING ──────────────────────────────────────────────────────────────────
# Weights are like a sheep's hair: they keep growing, and what has stopped
# growing should be trimmed rather than carried at full length forever.
#
# An entry is COMPUTATIONALLY COMPLETE when nothing is left to solve for -- every
# piece of memory it refers to has been resolved adequately and no new computation
# has disturbed it for a quiet stretch. At that point its creation date is no
# longer doing any work, because the entry is not going anywhere: the date is
# trimmed away and replaced by the marker <computed>.
#
# The trim is reversible, and that is the point. When a later computation would
# MODIFY a sheared entry, the <computed> marker is replaced by a fresh creation
# date and its birth tick is reset to now. The entry starts aging again from the
# moment it became unsettled, not from when it was first written. Age therefore
# measures time-since-last-unsettled in computations, which is what "how current
# is this" actually means for a thought.
#
# Reads do not un-shear. Only a modifying write does, so consulting a settled
# entry leaves it settled.
COMPUTED_TAG = "<computed>"
# Computations of stillness before an entry is considered settled.
SHEAR_QUIESCENCE = 50


def is_computed(filename, key=None, ledger=None):
    """True when this key has been sheared and nothing is outstanding for it."""
    ledger = _load_weight_ledger() if ledger is None else ledger
    return ledger.get(AGE_DATE_SECTION, {}).get(_age_key(filename, key)) == COMPUTED_TAG


def mark_computed(ledger, filename, key=None):
    """Shear: trim the creation date down to the <computed> marker."""
    k = _age_key(filename, key)
    if k not in ledger.get(AGE_BORN_SECTION, {}):
        return False
    dates = ledger.setdefault(AGE_DATE_SECTION, {})
    if dates.get(k) == COMPUTED_TAG:
        return False
    dates[k] = COMPUTED_TAG
    return True


def clear_computed(ledger, filename, key, now):
    """Regrow: a modifying computation re-stamps a sheared entry with a date."""
    k = _age_key(filename, key)
    dates = ledger.setdefault(AGE_DATE_SECTION, {})
    if dates.get(k) != COMPUTED_TAG:
        return False
    dates[k] = float(int(time.time()))
    ledger.setdefault(AGE_BORN_SECTION, {})[k] = float(now)
    return True


def _shear_settled(ledger, now, quiescence=None):
    """Trim every key that has gone quiet. Runs during an ordinary ledger save.

    Kept inside the engine's own atomic save rather than run by the daemon, so
    there is never a second writer racing the ledger. The daemon reports the
    flock; the engine does the shearing.
    """
    quiescence = SHEAR_QUIESCENCE if quiescence is None else quiescence
    seen = ledger.get(AGE_SEEN_SECTION, {})
    dates = ledger.setdefault(AGE_DATE_SECTION, {})
    trimmed = 0
    for k, last in list(seen.items()):
        if dates.get(k) == COMPUTED_TAG:
            continue
        try:
            idle = now - int(last)
        except (TypeError, ValueError):
            continue
        if idle >= quiescence:
            dates[k] = COMPUTED_TAG
            trimmed += 1
    return trimmed


def computation_boot():
    """Record a program initialization. Called once when a chat engine starts."""
    try:
        ledger = _load_weight_ledger()
        meta = ledger.setdefault(AGE_META_SECTION, {})
        now = computation_now()
        meta["now"] = float(now)
        meta["total"] = float(now)
        meta["runs"] = float(int(float(meta.get("runs", 0) or 0)) + 1)
        meta["session_start"] = float(now)
        meta.setdefault("genesis", float(int(time.time())))
        _save_weight_ledger(ledger)
        return now
    except Exception:
        return computation_now()


def computations_total():
    """Lifetime computations recorded in the ledger, across every run."""
    ledger = _load_weight_ledger()
    meta = ledger.get(AGE_META_SECTION, {})
    try:
        return int(float(meta.get("total", meta.get("now", 0)) or 0))
    except (TypeError, ValueError):
        return computation_now()


def computations_this_run():
    """Computations performed since this program initialization."""
    ledger = _load_weight_ledger()
    try:
        start = int(float(ledger.get(AGE_META_SECTION, {}).get("session_start", 0) or 0))
    except (TypeError, ValueError):
        start = 0
    return max(0, computation_now() - start)


def _stamp_age(ledger, filename, key, now, modifies=True):
    """Record first sighting, refresh last sighting, and count the use.

    modifies=False marks a read. A read refreshes last-seen but never un-shears
    a settled entry, because consulting something is not the same as changing it.
    """
    k = _age_key(filename, key)
    born = ledger.setdefault(AGE_BORN_SECTION, {})
    if k not in born:
        born[k] = float(now)
        if key is None:
            # Creation date is a starting reference, kept at file level only so
            # the ledger does not carry a timestamp per token.
            ledger.setdefault(AGE_DATE_SECTION, {})[k] = float(int(time.time()))
    elif modifies:
        # A modifying computation regrows a sheared entry: the <computed> marker
        # becomes a fresh creation date and the birth tick resets to now.
        clear_computed(ledger, filename, key, now)
    ledger.setdefault(AGE_SEEN_SECTION, {})[k] = float(now)
    uses = ledger.setdefault(AGE_USES_SECTION, {})
    uses[k] = uses.get(k, 0.0) + 1.0


def _stamp_meta(ledger, now):
    meta = ledger.setdefault(AGE_META_SECTION, {})
    meta["now"] = float(now)
    meta["total"] = float(now)          # lifetime computations across every run
    meta.setdefault("runs", 1.0)        # program initializations recorded
    meta.setdefault("session_start", 0.0)
    meta.setdefault("genesis", float(int(time.time())))


def age_in_computations(filename, key=None, ledger=None):
    """How many computations have been processed since this was created."""
    ledger = _load_weight_ledger() if ledger is None else ledger
    born = ledger.get(AGE_BORN_SECTION, {}).get(_age_key(filename, key))
    if born is None:
        return None
    return max(0, computation_now() - int(born))


def computations_since_access(filename, key=None, ledger=None):
    """How many computations have been processed since this was last touched."""
    ledger = _load_weight_ledger() if ledger is None else ledger
    seen = ledger.get(AGE_SEEN_SECTION, {}).get(_age_key(filename, key))
    if seen is None:
        return None
    return max(0, computation_now() - int(seen))


def weight_uses(filename, key=None, ledger=None):
    ledger = _load_weight_ledger() if ledger is None else ledger
    return int(ledger.get(AGE_USES_SECTION, {}).get(_age_key(filename, key), 0))


def created_date_reference(filename, key=None, ledger=None):
    """Epoch seconds when this was last unsettled, or None if sheared/untracked."""
    ledger = _load_weight_ledger() if ledger is None else ledger
    stamp = ledger.get(AGE_DATE_SECTION, {}).get(_age_key(filename, key))
    if stamp is None or isinstance(stamp, str):
        return None
    return int(stamp)


def weight_age_report(filename, key=None):
    """One readable line describing age in computations."""
    ledger = _load_weight_ledger()
    age = age_in_computations(filename, key, ledger)
    if age is None:
        return f"{_age_key(filename, key)}: not yet tracked"
    idle = computations_since_access(filename, key, ledger)
    uses = weight_uses(filename, key, ledger)
    parts = [f"{_age_key(filename, key)}: created {age} computation(s) ago",
             f"last touched {idle} computation(s) ago",
             f"{uses} use(s)"]
    if is_computed(filename, key, ledger):
        parts.append("state <computed> (settled; nothing left to solve for)")
    else:
        ref = created_date_reference(filename, ledger)
        if ref:
            parts.append("reference date " + time.strftime("%Y-%m-%dT%H:%M:%S", time.localtime(ref)))
    return " | ".join(parts)

def update_memory_weights(path, text, multiplier=1.0, reason="memory write", entry_text=None):
    """
    Increase the local importance of words stored/read in a specific memory file.

    The ledger is file-local:
      cheesecake can have one weight in definitions.txt and a different weight
      in almanac.txt after later reclassification.
    """
    filename = os.path.basename(str(path))
    if filename == os.path.basename(MEMORY_WEIGHTS_TXT):
        return

    tokens = _tokenize_weight_words(text)
    if not tokens:
        return

    ledger = _load_weight_ledger()
    section = ledger.setdefault(filename, {})

    for token in tokens:
        section[token] = section.get(token, 0.0) + float(multiplier)

    # Computation-based aging, recorded alongside importance in the same ledger.
    # entry_text is optional so every existing caller keeps working unchanged;
    # callers that know which entry they wrote can stamp entry-level age too.
    now = computation_now()
    # multiplier 1.0 marks a write; 0.10 marks read-reinforcement. Only a write
    # counts as a modification, so reading a settled entry leaves it settled.
    modifies = float(multiplier) >= 1.0
    _stamp_meta(ledger, now)
    _stamp_age(ledger, filename, None, now, modifies)
    for token in tokens:
        _stamp_age(ledger, filename, token, now, modifies)
    if entry_text:
        _stamp_age(ledger, filename, entry_key(entry_text), now, modifies)
    # Trim what has gone quiet, inside this same atomic save.
    _shear_settled(ledger, now)

    _save_weight_ledger(ledger)

    record_memory_io(
        "store",
        MEMORY_WEIGHTS_TXT,
        what=f"token importance for {filename}",
        why=f"trace importance of words involved in {reason}",
        refresh=False
    )


def rebuild_memory_weights():
    """
    Recompute weights.txt from the current contents of every known semantic memory.

    REFINEMENT:
    This is useful after manual edits or major reclassification so the ledger can
    be regenerated from the actual files rather than only incremental events.
    """
    # A rebuild recomputes token importance from current file contents, but the
    # aging sections describe history that cannot be recovered from contents.
    # Carry them across rather than discarding what the counter has recorded.
    _preserved_age = {}
    try:
        _existing = _load_weight_ledger()
        for _sec in AGE_SECTIONS:
            if _sec in _existing:
                _preserved_age[_sec] = _existing[_sec]
    except Exception:
        _preserved_age = {}

    ledger = {}
    ledger.update(_preserved_age)

    semantic_paths = [spec["path"] for spec in GODDESS_MEMORY_FILES]
    semantic_paths += [AMDREAM_TXT, IMAGES_TXT, AUDIO_TXT, VIDEO_TXT, TEXT_LOG_TXT]

    for path in semantic_paths:
        if not os.path.exists(path):
            continue
        filename = os.path.basename(path)
        try:
            content = read_memory_file(
                path,
                what=f"{memory_semantics(path).get('role', 'memory')} for weight rebuild",
                why="recalculate localized token importance from current stored contents",
                refresh=False
            )
        except Exception:
            continue

        words = _tokenize_weight_words(content)
        if not words:
            continue

        section = ledger.setdefault(filename, {})
        for word in words:
            section[word] = section.get(word, 0.0) + 1.0

    _save_weight_ledger(ledger)
    update_gui_stats(gui_progress_value, gui_progress_label, gui_system_message)
    return f"[Weights] Rebuilt localized token ledger for {len(ledger)} memory files."


def reclassify_memory_entry(
    source_path,
    destination_path,
    text,
    reason,
    duplicate=True,
    source_note=True,
):
    """
    Reclassify a specific piece of information after post-training understanding changes.

    duplicate=True:
      preserve the original and copy the entry to the new semantic destination.

    duplicate=False:
      copy to destination and record a source-side reclassification note. Physical
      deletion of arbitrary prose is intentionally avoided unless a future structured
      entry system can identify exact entry boundaries safely.

    EXAMPLE:
      cheesecake may first appear in definitions.txt, then later be recognized as
      culinary/reference material appropriate for almanac.txt.
    """
    src_name = os.path.basename(str(source_path))
    dst_name = os.path.basename(str(destination_path))
    dst_sem = memory_semantics(destination_path)
    src_sem = memory_semantics(source_path)
    stamp = time.strftime("%Y-%m-%dT%H:%M:%S")

    entry = (
        f"\n[RECLASSIFIED_MEMORY]\n"
        f"timestamp: {stamp}\n"
        f"source: {src_name}\n"
        f"destination: {dst_name}\n"
        f"reason: {reason}\n"
        f"mode: {'duplicate' if duplicate else 'move-intent'}\n"
        f"content: {text}\n"
        f"[/RECLASSIFIED_MEMORY]\n"
    )

    append_memory_file(
        destination_path,
        entry,
        what=f"reclassified {dst_sem.get('role', 'memory')} entry",
        why=reason
    )
    update_memory_weights(
        destination_path,
        text,
        multiplier=1.5,
        reason=f"reclassification into {dst_name}"
    )

    if source_note:
        note = (
            f"\n[RECLASSIFICATION_NOTE]\n"
            f"timestamp: {stamp}\n"
            f"destination: {dst_name}\n"
            f"reason: {reason}\n"
            f"content_reference: {text[:240]}\n"
            f"[/RECLASSIFICATION_NOTE]\n"
        )
        append_memory_file(
            source_path,
            note,
            what=f"{src_sem.get('role', 'memory')} reclassification provenance",
            why=f"record that this information was reinterpreted as {dst_name}"
        )

    return (
        f"[Memory] Reclassified '{text[:60]}' from {src_name} to {dst_name} "
        f"({'duplicated' if duplicate else 'move-intent recorded'})."
    )


# ── GODDESS MEMORY REGISTRY ──────────────────────────────────────────────────
# These files remain plain text and user-editable. Missing files are initialized
# with headers, but their absence never prevents the model or Matrix from running.
# Priority controls context loading order; max_chars prevents a single large file
# from crowding every other memory layer out of the prompt.
GODDESS_MEMORY_FILES = [
    {"path": ACTIVE_CONTEXT_TXT, "role": "ACTIVE_CONTEXT", "priority": 100, "max_chars": 5000,
     "header": "# Active Context — current work, immediate goals, and unresolved details\n"},
    {"path": PERSONA_TXT, "role": "PERSONA", "priority": 95, "max_chars": 5000,
     "header": "# Persona — persistent self-description and behavioral preferences\n"},
    {"path": CREATURES_TXT, "role": "CREATURES", "priority": 90, "max_chars": 7000,
     "header": "# Creatures — entities, species, companions, characters, and relationships\n"},
    {"path": DECISIONS_TXT, "role": "DECISIONS", "priority": 85, "max_chars": 5000,
     "header": "# Decisions — accepted architectural and behavioral decisions\n"},
    {"path": FACTS_TXT, "role": "FACTS", "priority": 80, "max_chars": 5000,
     "header": "# Facts — stable observations and verified local information\n"},
    {"path": ENCYCLOPEDIA_TXT, "role": "ENCYCLOPEDIA", "priority": 75, "max_chars": 8000,
     "header": "# Encyclopedia — developed explanatory knowledge by subject\n"},
    {"path": DICTIONARY_TXT, "role": "DICTIONARY", "priority": 70, "max_chars": 5000,
     "header": "# Dictionary — terms, lexical meanings, spelling, and usage\n"},
    {"path": DEFINITIONS_TXT, "role": "DEFINITIONS_RAW", "priority": 68, "max_chars": 5000,
     "header": "# Definitions — raw tokens awaiting analysis, triage provenance records (TRIAGE_RECORD TRIAGE_RAW GENTEXT_CREATED), and concept-to-definition relationships.\n"},
    {"path": THESAURUS_TXT, "role": "THESAURUS", "priority": 65, "max_chars": 4000,
     "header": "# Thesaurus — semantic relationships and alternatives\n"},
    {"path": ALMANAC_TXT, "role": "ALMANAC", "priority": 60, "max_chars": 6000,
     "header": "# Almanac — compact reference records, timelines, and measurements\n"},
    {"path": RELIGION_TXT, "role": "RELIGION", "priority": 58, "max_chars": 5000,
     "header": "# Religion — specifically religious, spiritual, theological, or metaphysical material\n"},
    {"path": EXPERIMENTAL_TXT, "role": "EXPERIMENTAL", "priority": 55, "max_chars": 5000,
     "header": "# Experimental — hypotheses, experiments, tentative ideas, and unverified concepts\n"},
    {"path": NOTES_XTX, "role": "PLUGIN_REGISTRY", "priority": 52, "max_chars": 3000,
     "header": "# Plugin Registry — detected executable tools and linked data\n"},
    {"path": ERRORS_TXT, "role": "ERRORS", "priority": 45, "max_chars": 3500,
     "header": "# Errors — failures, diagnoses, and successful repairs\n"},
    {"path": OUTPUT_VOCAB_TXT, "role": "OUTPUT_VOCABULARY", "priority": 40, "max_chars": 3000,
     "header": "# Output Vocabulary — preferred output forms and learned presentation terms\n"},
    {"path": CHAT_LOG, "role": "JOURNAL", "priority": 20, "max_chars": 8000,
     "header": "# Journal — chronological interactions, events, and provenance\n"},
]

for lf in [AMDREAM_TXT, IMAGES_TXT, AUDIO_TXT, VIDEO_TXT, TEXT_LOG_TXT, MEMORY_WEIGHTS_TXT, TRASH_XTX]:
    if not os.path.exists(lf):
        with open(lf, "w", encoding="utf-8") as f:
            f.write(f"# {os.path.basename(lf)} Initialization\n")

def initialize_goddess_memory_files():
    for spec in GODDESS_MEMORY_FILES:
        path = spec["path"]
        os.makedirs(os.path.dirname(path), exist_ok=True)
        if not os.path.exists(path):
            with open(path, "w", encoding="utf-8") as f:
                f.write(spec["header"])

def _tail_text(text, max_chars):
    """Keep the most recent material while preserving a truncation marker."""
    if len(text) <= max_chars:
        return text
    return "[...OLDER CONTENT OMITTED FROM ACTIVE CONTEXT...]\n" + text[-max_chars:]

def load_goddess_memory_context(total_budget=36000):
    """
    Load the writable GoddessMatrix memory layers in priority order.
    The files remain independent; this only creates a bounded prompt snapshot.
    Returns (combined_context, manifest).
    """
    sections = []
    manifest = []
    remaining = max(1000, int(total_budget))

    for spec in sorted(GODDESS_MEMORY_FILES, key=lambda s: s["priority"], reverse=True):
        path = spec["path"]
        if remaining <= 0 or not os.path.exists(path):
            continue
        try:
            sem = memory_semantics(path)
            raw = read_memory_file(
                path,
                what=f"{spec['role']} context",
                why=sem.get("purpose", f"load {spec['role']} into bounded active context"),
                refresh=False
            ).strip()
        except OSError as exc:
            manifest.append({"role": spec["role"], "path": path, "loaded": False, "error": str(exc)})
            continue
        if not raw:
            continue

        allowed = min(spec["max_chars"], remaining)
        selected = _tail_text(raw, allowed)
        sections.append(
            f"\n[GODDESS_MEMORY role={spec['role']} file={os.path.basename(path)}]\n"
            f"{selected}\n[/GODDESS_MEMORY]\n"
        )
        used = len(selected)
        remaining -= used
        manifest.append({
            "role": spec["role"], "path": path, "priority": spec["priority"],
            "source_chars": len(raw), "loaded_chars": used, "loaded": True,
        })

    try:
        with open(MEMORY_MANIFEST_JSON, "w", encoding="utf-8") as f:
            json.dump({"updated": time.strftime('%Y-%m-%dT%H:%M:%S'),
                       "budget": total_budget, "files": manifest}, f, indent=2)
    except OSError:
        pass

    # Append gentext dynamic store context AFTER named schema files.
    # Named files always load first and consume budget first; gentext
    # only fills remaining space so it never displaces established memory.
    gentext_ctx = _get_gentext_context_for_prompt(
        max_chars=min(6000, max(0, remaining))
    )

    # One refresh after the bounded memory scan prevents dozens of GUI rewrites
    # while still showing the most recently read semantic file.
    update_gui_stats(gui_progress_value, gui_progress_label, gui_system_message)
    return "".join(sections) + gentext_ctx, manifest

def initialize_gui_files():
    """
    Ensures the .noq directory and required GUI communication files exist 
    so the bash secondary terminal has a valid canvas to render immediately.
    """
    os.makedirs(NOQ_DIR, exist_ok=True)
    
    # 1. Seed the default ASCII Art if the file is missing
    if not os.path.exists(ASCIIART_TXT):
        with open(ASCIIART_TXT, "w", encoding="utf-8") as f:
            f.write(
                "    ______   ____            __\n"
                "   / AI  /  / __/___  _____/ /_\n"
                "  /_____/  / /_/ __ `/ ___/ __/\n"
                " Goddess  / __/ /_/ / /  / /_\n"
                " Matrix  /_/  `____/_/   `__/\n"
            )
            
    # 2. Seed the multi-view text panel with default structures
    if not os.path.exists(TEXTART):
        with open(TEXTART, "w", encoding="utf-8") as f:
            f.write(
                "[VIEW:commands] COMMANDS\n"
                "Awaiting AItech engine telemetry...\n"
                "[/VIEW]\n"
                "[VIEW:stats] STATS\n"
                "Status: Python Engine Connected\n"
                "[/VIEW]\n"
                "[PROGRESS:0] BOOT SEQUENCE\n"
            )
            
    # 3. Seed the append-only chat log
    if not os.path.exists(CHATART):
        with open(CHATART, "w", encoding="utf-8") as f:
            f.write("# chatart.txt — append-only chat log\n")

# ════════════════════════════════════════════════════════════════════════════
# UNSCHEMA TRIAGE + GENTEXT DYNAMIC STORE ENGINE
# ════════════════════════════════════════════════════════════════════════════
# Named schema files (GODDESS_MEMORY_FILES) always take priority.
# This system handles files Qwen invents outside that schema:
#   - Useful filenames → promoted to dgapi/gentext/ as dynamic stores
#   - Non-useful filenames → content redistributed into schema files
#   - All events recorded in definitions.txt as provenance
#
# gentext files are:
#   - Secondary to named schema files in context loading
#   - Listed in Qwen prompts so Qwen can write to them directly
#   - Keyword-scored and evolving: each write updates their scoring terms

# ── SCHEMA MEMBERSHIP SET ────────────────────────────────────────────────
# Basenames that are part of the named schema.  Nothing in this set
# will ever be triaged, renamed, or moved.
_SCHEMA_BASENAMES = {
    "journal.txt", "dictionary.txt", "definitions.txt", "almanac.txt",
    "facts.txt", "decisions.txt", "errors.txt", "active_context.txt",
    "experimental.txt", "thesaurus.txt", "encyclopedia.txt", "creatures.txt",
    "persona.txt", "religion.txt", "output_vocabulary.txt", "amdream.txt",
    "images.txt", "audio.txt", "video.txt", "text_logs.txt", "weights.txt",
    "notes.xtx", "memory_schema.json", "memory_manifest.json",
    "confidence.json", "theory_weights.json", "theory_weights.txt", "prefs.json",
}

# ── KEYWORD SCORING INDEX ────────────────────────────────────────────────
# Each named file has a set of keywords.  Triage chunks score against these
# to find the best redistribution destination.
_DEST_KEYWORDS = {
    "facts.txt":          ["verified","proven","fact","true","confirmed","observed","stable","established"],
    "decisions.txt":      ["decision","decided","accepted","architectural","resolved","chosen","agreed","adopted"],
    "errors.txt":         ["error","fail","bug","crash","exception","traceback","wrong","broken","fix","repair","invalid"],
    "encyclopedia.txt":   ["overview","system","architecture","explains","describes","about","concept","history","background"],
    "dictionary.txt":     ["word","term","lexical","spelling","usage","means","definition","language","vocabulary"],
    "thesaurus.txt":      ["synonym","antonym","alternative","similar","related","equivalent","contrast","opposite"],
    "almanac.txt":        ["date","timeline","measurement","record","timestamp","reference","schedule","table","metric"],
    "religion.txt":       ["spiritual","theological","metaphysical","belief","sacred","divine","faith","ritual","doctrine"],
    "experimental.txt":   ["hypothesis","tentative","unverified","maybe","might","speculative","idea","explore","proposed"],
    "creatures.txt":      ["creature","entity","species","character","companion","relationship","being","race","faction"],
    "persona.txt":        ["self","identity","behavioral","persistent","personality","trait","my nature","i believe"],
    "amdream.txt":        ["dream","ponder","hallucinate","subconscious","defrag","refactor","wake","inception"],
    "active_context.txt": ["current","active","immediate","goal","task","working","now","pending","in progress"],
    "output_vocabulary.txt":["output","presentation","format","vocabulary","preferred","style","render","display"],
    "audio.txt":          ["audio","sound","frequency","wav","music","hear","tone","playback","sample"],
    "images.txt":         ["image","visual","pixel","png","picture","color","render","jpg","grid","rgb"],
    "video.txt":          ["video","frame","mp4","gif","animation","temporal","sequence","motion"],
    "text_logs.txt":      ["generated text","artifact","provenance","text export","num dir","wake dream text"],
    "journal.txt":        ["session","interaction","event","chronological","log","happened","timestamp","history"],
}

# ── TRIAGE HELPERS ───────────────────────────────────────────────────────

def _score_chunk_triage(chunk_lower, dest_file):
    """Score a lowercased chunk against a destination file's keyword list."""
    return sum(1 for kw in _DEST_KEYWORDS.get(dest_file, []) if kw in chunk_lower)

def _best_triage_dest(chunk):
    """
    Return the schema file path that best matches a chunk.
    Returns None if no keyword scores above zero (chunk goes to definitions.txt raw).
    Named schema files only — gentext files are never redistribution targets.
    """
    chunk_lower = chunk.lower()
    best_score, best_path = 0, None
    for spec in GODDESS_MEMORY_FILES:
        fname = os.path.basename(spec["path"])
        if fname in ("definitions.txt", "notes.xtx", "weights.txt"): continue
        score = _score_chunk_triage(chunk_lower, fname)
        if score > best_score:
            best_score, best_path = score, spec["path"]
    return best_path if best_score > 0 else None

def _chunk_for_triage(text, min_words=6, max_words=60):
    """
    Split text into semantic chunks for token-by-token redistribution.
    Cascade: paragraphs → lines → sentences → word-window fallback.
    """
    chunks = []
    paragraphs = [p.strip() for p in re.split(r"\n\n+", text) if p.strip()]
    if len(paragraphs) > 1:
        for para in paragraphs:
            if len(para.split()) >= min_words:    chunks.append(para)
            elif chunks:                           chunks[-1] += " " + para
            else:                                  chunks.append(para)
        return [c for c in chunks if c.strip()]
    lines = [ln.strip() for ln in text.splitlines() if ln.strip()]
    if len(lines) > 1:
        buf = []
        for ln in lines:
            buf.append(ln)
            if len(" ".join(buf).split()) >= min_words:
                chunks.append(" ".join(buf)); buf = []
        if buf: (chunks.__setitem__(-1, chunks[-1]+" "+" ".join(buf)) if chunks else chunks.append(" ".join(buf)))
        return [c for c in chunks if c.strip()]
    sentences = re.split(r"(?<=[.!?])\s+", text.strip())
    if len(sentences) > 1:
        buf = []
        for s in sentences:
            buf.append(s)
            if len(" ".join(buf).split()) >= min_words:
                chunks.append(" ".join(buf)); buf = []
        if buf: (chunks.__setitem__(-1, chunks[-1]+" "+" ".join(buf)) if chunks else chunks.append(" ".join(buf)))
        return [c for c in chunks if c.strip()]
    words = text.split()
    return [" ".join(words[i:i+max_words]) for i in range(0, len(words), max_words) if words[i:i+max_words]]

def _triage_append(path, text):
    """Append to any file, creating it if needed."""
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "a", encoding="utf-8") as f: f.write(text)

def _triage_move_to_processed(filepath, fname, stamp):
    """Move a triaged file to PROCESSED_DIR with a collision-safe name."""
    os.makedirs(PROCESSED_DIR, exist_ok=True)
    safe = stamp.replace(":", "-")
    dest = os.path.join(PROCESSED_DIR, f"triaged_{safe}_{fname}")
    if os.path.exists(dest):
        dest = os.path.join(PROCESSED_DIR, f"triaged_{safe}_{int(time.time())}_{fname}")
    try: shutil.move(filepath, dest)
    except Exception: pass

def _triage_unschema_file(filepath):
    """
    Redistribute a single unschema file into named schema stores.
    Records provenance in definitions.txt.  Moves original to processed/.
    """
    fname = os.path.basename(filepath)
    stamp = time.strftime("%Y-%m-%dT%H:%M:%S")
    try:
        raw = Path(filepath).read_text(encoding="utf-8", errors="ignore").strip()
    except Exception as exc:
        return {"file": fname, "error": str(exc)}
    chunks = _chunk_for_triage(raw) if raw else []
    routing = {}; unrouted = []
    for chunk in chunks:
        dest = _best_triage_dest(chunk)
        if dest is None:
            unrouted.append(chunk)
        else:
            dest_base = os.path.basename(dest)
            routing[dest_base] = routing.get(dest_base, 0) + 1
            _triage_append(dest, f"\n[TRIAGE_FROM: {fname} | {stamp}]\n{chunk}\n[/TRIAGE_FROM]\n")
    if unrouted:
        _triage_append(DEFINITIONS_TXT,
            f"\n[TRIAGE_RAW | source: {fname} | {stamp}]\n" + "\n".join(unrouted) + "\n[/TRIAGE_RAW]\n")
        routing["definitions.txt(unmatched)"] = len(unrouted)
    dest_summary = "; ".join(f"{k}: {v}" for k,v in routing.items()) or "none"
    _triage_append(DEFINITIONS_TXT,
        f"\n[TRIAGE_RECORD]\ntimestamp: {stamp}\nsource_file: {fname}\n"
        f"status: REDISTRIBUTED\ntotal_chunks: {len(chunks)}\nrouted_to: {dest_summary}\n"
        f"description: Invented file redistributed by keyword-scored triage.\n[/TRIAGE_RECORD]\n")
    _triage_move_to_processed(filepath, fname, stamp)
    return {"file": fname, "chunks": len(chunks), "routed": routing}

# ── GENTEXT SCHEMA I/O ───────────────────────────────────────────────────

def _load_gentext_schema_safe():
    """Load gentext_schema.json without raising on missing/corrupt file."""
    if not os.path.exists(GENTEXT_SCHEMA_PATH):
        return {"version": 1, "files": {}}
    try:
        with open(GENTEXT_SCHEMA_PATH, "r", encoding="utf-8") as f:
            data = json.load(f)
        data.setdefault("files", {})
        return data
    except Exception:
        return {"version": 1, "files": {}}

def _save_gentext_schema_safe(data):
    """Write gentext_schema.json atomically."""
    tmp = GENTEXT_SCHEMA_PATH + ".tmp"
    os.makedirs(os.path.dirname(GENTEXT_SCHEMA_PATH), exist_ok=True)
    with open(tmp, "w", encoding="utf-8") as f: json.dump(data, f, indent=2, ensure_ascii=False)
    os.replace(tmp, GENTEXT_SCHEMA_PATH)

def _gentext_tokenize(text):
    """Extract lowercase alpha tokens ≥4 chars for keyword weighting."""
    return [w.lower() for w in re.findall(r"[a-zA-Z]{4,}", text)]

def _update_gentext_kw_weights(existing, new_tokens, max_kw=60):
    """Merge new_tokens into keyword weight dict, keeping top max_kw."""
    for t in new_tokens: existing[t] = existing.get(t, 0) + 1
    if len(existing) > max_kw:
        trimmed = sorted(existing.items(), key=lambda kv: kv[1], reverse=True)
        existing = dict(trimmed[:max_kw])
    return existing

# ── FILENAME UTILITY EVALUATOR ───────────────────────────────────────────

_GENERIC_SINGLE = {"file","data","output","input","log","temp","test",
                   "misc","other","stuff","thing","text","note","info",
                   "new","old","tmp","backup","copy","draft"}

def _evaluate_filename_utility(fname):
    """
    Decide if an invented filename represents a useful new semantic category.
    Returns (is_useful, role, purpose, initial_keywords).
    Permissive by design — the ecosystem should grow naturally.
    Schema files (in _SCHEMA_BASENAMES) are never considered here.
    """
    stem = re.sub(r"\.(txt|json|md)$", "", fname, flags=re.I)
    parts = re.split(r"[_\-\s]+", stem)
    expanded = []
    for p in parts:
        expanded.extend(re.sub(r"(?<=[a-z])(?=[A-Z])", "_", p).split("_"))
    parts = [p.lower() for p in expanded if p]
    real = [p for p in parts if len(p) >= 3]
    if not real: return False, None, None, []
    digit_ratio = sum(c.isdigit() for c in stem) / max(len(stem), 1)
    if digit_ratio > 0.4: return False, None, None, []
    if len(real) == 1 and real[0] in _GENERIC_SINGLE: return False, None, None, []
    role = "_".join(p.upper() for p in real)
    purpose = (f"Dynamically discovered semantic store. "
               f"Inferred concept: {' '.join(real)}. "
               f"Use terms evolve from writes.")
    seen = set(); kw = []
    for k in real + [stem.lower()]:
        if k not in seen: seen.add(k); kw.append(k)
    return True, role, purpose, kw

# ── GENTEXT FILE MANAGEMENT ──────────────────────────────────────────────

def _register_gentext_file(fname, role, purpose, kw, initial_content=""):
    """
    Formally register a gentext file and optionally seed with content.
    Returns the absolute path to the gentext file.
    """
    os.makedirs(GENTEXT_DIR, exist_ok=True)
    file_path = os.path.join(GENTEXT_DIR, fname)
    stamp = time.strftime("%Y-%m-%dT%H:%M:%S")
    schema = _load_gentext_schema_safe()
    if fname not in schema["files"]:
        kw_weights = {k: 1 for k in kw}
        if initial_content:
            kw_weights = _update_gentext_kw_weights(kw_weights, _gentext_tokenize(initial_content))
        schema["files"][fname] = {
            "role": role, "purpose": purpose, "accepts": kw[:],
            "rejects": [], "created": stamp, "last_written": stamp,
            "write_count": 0, "total_chars": 0, "keyword_weights": kw_weights,
        }
    else:
        entry = schema["files"][fname]
        if initial_content:
            entry["keyword_weights"] = _update_gentext_kw_weights(
                entry.get("keyword_weights", {}), _gentext_tokenize(initial_content))
        top = sorted(entry["keyword_weights"].items(), key=lambda kv: kv[1], reverse=True)[:8]
        entry["accepts"] = [k for k,_ in top]
    _save_gentext_schema_safe(schema)
    if not os.path.exists(file_path):
        with open(file_path, "w", encoding="utf-8") as f:
            f.write(f"# {fname} — Dynamic semantic store\n# Role: {role}\n"
                    f"# Purpose: {purpose}\n# Created: {stamp}\n\n")
    if initial_content:
        _append_to_gentext(fname, initial_content)
    return file_path

def _append_to_gentext(fname, content):
    """
    Append content to a gentext file and evolve its keyword weights.
    Auto-registers the file if not yet known.
    """
    file_path = os.path.join(GENTEXT_DIR, fname)
    stamp = time.strftime("%Y-%m-%dT%H:%M:%S")
    schema = _load_gentext_schema_safe()
    if fname not in schema["files"]:
        is_useful, role, purpose, kw = _evaluate_filename_utility(fname)
        if not is_useful:
            role    = fname.replace(".txt", "").upper()
            purpose = f"Auto-registered gentext file: {fname}"
            kw      = []
        _register_gentext_file(fname, role, purpose, kw)
        schema = _load_gentext_schema_safe()
    entry = schema["files"][fname]
    entry["keyword_weights"] = _update_gentext_kw_weights(
        entry.get("keyword_weights", {}), _gentext_tokenize(content))
    top = sorted(entry["keyword_weights"].items(), key=lambda kv: kv[1], reverse=True)[:8]
    entry["accepts"]      = [k for k,_ in top]
    entry["last_written"] = stamp
    entry["write_count"]  = entry.get("write_count", 0) + 1
    entry["total_chars"]  = entry.get("total_chars", 0) + len(content)
    _save_gentext_schema_safe(schema)
    os.makedirs(GENTEXT_DIR, exist_ok=True)
    with open(file_path, "a", encoding="utf-8") as f:
        f.write(f"\n[GENTEXT_ENTRY | {stamp}]\n{content}\n[/GENTEXT_ENTRY]\n")

def _get_gentext_context_for_prompt(max_chars=4000):
    """
    Load gentext file content for inclusion in the local model context.
    Most-frequently-written files load first.  Never displaces named schema content.
    """
    schema = _load_gentext_schema_safe()
    if not schema.get("files"): return ""
    entries = sorted(schema["files"].items(),
                     key=lambda kv: kv[1].get("write_count", 0), reverse=True)
    sections = []; used = 0
    for fname, entry in entries:
        file_path = os.path.join(GENTEXT_DIR, fname)
        if not os.path.exists(file_path): continue
        try:
            raw = Path(file_path).read_text(encoding="utf-8", errors="ignore").strip()
        except OSError: continue
        if not raw: continue
        budget = min(max_chars - used, 2000)
        if budget <= 0: break
        snippet = raw[-budget:] if len(raw) > budget else raw
        role = entry.get("role", "GENTEXT")
        sections.append(f"\n[GENTEXT_MEMORY role={role} file={fname}]\n{snippet}\n[/GENTEXT_MEMORY]\n")
        used += len(snippet)
    return "".join(sections)

# ── TRIAGE-TO-GENTEXT BRIDGE ─────────────────────────────────────────────

def _triage_or_promote(filepath):
    """
    Decision point for each unschema file:
      - Useful filename → register in gentext/, write content there,
        record provenance in definitions.txt
      - Not useful       → redistribute tokens into schema files
    Returns result dict.
    """
    fname = os.path.basename(filepath)
    stamp = time.strftime("%Y-%m-%dT%H:%M:%S")
    try:
        content = Path(filepath).read_text(encoding="utf-8", errors="ignore").strip()
    except Exception as exc:
        return {"file": fname, "handled": False, "error": str(exc)}
    is_useful, role, purpose, kw = _evaluate_filename_utility(fname)
    if is_useful:
        gentext_path = _register_gentext_file(fname, role, purpose, kw, content)
        excerpt = content[:200].replace("\n", " ") if content else "(empty)"
        _triage_append(DEFINITIONS_TXT,
            f"\n[GENTEXT_CREATED]\ntimestamp: {stamp}\nsource_file: {fname}\n"
            f"gentext_path: {gentext_path}\nrole: {role}\npurpose: {purpose}\n"
            f"initial_keywords: {', '.join(kw)}\ncontent_excerpt: {excerpt}\n"
            f"description: Useful filename promoted to dynamic gentext store.\n"
            f"[/GENTEXT_CREATED]\n")
        _triage_move_to_processed(filepath, fname, stamp)
        update_gui_chat("SYS", f"Gentext created: {fname} [{role}]")
        return {"file": fname, "handled": True, "role": role, "path": gentext_path}
    else:
        result = _triage_unschema_file(filepath)
        result["handled"] = False
        update_gui_chat("SYS", f"Triaged: {fname} → {len(result.get('routed',{}))} dests")
        return result

# ── MAIN TRIAGE SCAN ─────────────────────────────────────────────────────

def _triage_scan():
    """
    Scan TRIAGE_SCAN_DIRS for .txt files not in _SCHEMA_BASENAMES.
    Called once per main loop iteration before process_intake_files().
    Named schema files are never touched.
    """
    schema_path_set = {os.path.abspath(s["path"]) for s in GODDESS_MEMORY_FILES}
    for d in TRIAGE_SCAN_DIRS:
        if not os.path.isdir(d): continue
        for fname in list(os.listdir(d)):
            if not fname.endswith(".txt"): continue
            if fname in _SCHEMA_BASENAMES: continue
            # Case-variant of a schema file — rename silently, do not triage
            if fname.lower() in {b.lower() for b in _SCHEMA_BASENAMES}:
                fpath = os.path.join(d, fname)
                correct = os.path.join(d, fname.lower())
                try:
                    if not os.path.exists(correct): shutil.move(fpath, correct)
                    else: _triage_move_to_processed(fpath, fname, time.strftime("%Y-%m-%dT%H:%M:%S"))
                except Exception: pass
                continue
            fpath = os.path.abspath(os.path.join(d, fname))
            if fpath in schema_path_set: continue
            _triage_or_promote(fpath)

# ════════════════════════════════════════════════════════════════════════════
# END TRIAGE + GENTEXT ENGINE
# ════════════════════════════════════════════════════════════════════════════



# ── TRAINING-SPECIFIC FUNCTIONS (from train_base_multimodal_decayv2) ─────────
def semantic_memory_training_records():
    """
    Richer foundational training records — 4 records per file plus
    routing examples. Mirrors generate_memory_semantic_records() from
    train_base_multimodal_decayv2.py.
    """
    records = []
    for filename, spec in MEMORY_SEMANTICS.items():
        role    = spec.get("role", "UNCLASSIFIED")
        purpose = spec.get("purpose", "")
        accepts = spec.get("accepts", "")
        rejects = spec.get("rejects", "")
        records.extend([
            (f"User: What is {filename} used for?\n"
             f"Assistant: [{role}] {purpose}"),
            (f"User: What belongs in {filename}?\n"
             f"Assistant: {accepts}."),
            (f"User: What should not be placed in {filename}?\n"
             f"Assistant: {rejects}."),
            (f"User: Should arbitrary memory be appended to {filename}?\n"
             f"Assistant: No. {filename} is a specialized {role} store. "
             f"Information must match its semantic purpose before being written there."),
        ])
    records.extend([
        # Routing examples teach judgment, not merely filename definitions.
        ("User: Route memory: The model uses an 8192-token context and this is "
         "verified from the active configuration.\n"
         "Assistant: DESTINATION=facts.txt REASON=verified factual proposition"),
        ("User: Route memory: Use (Active) in the GGUF filename while the model "
         "is loaded. This architecture was accepted for AItech.\n"
         "Assistant: DESTINATION=decisions.txt REASON=accepted architectural decision"),
        ("User: Route memory: Maybe future context storage could use a different "
         "hierarchical compression strategy.\n"
         "Assistant: DESTINATION=experimental.txt REASON=unverified development hypothesis"),
        ("User: Route memory: cnsl means the context-consolidation command.\n"
         "Assistant: DESTINATION=definitions.txt REASON=explicit definition of a command"),
        ("User: Route memory: Training crashed because device memory was exhausted.\n"
         "Assistant: DESTINATION=errors.txt REASON=runtime failure and debugging information"),
        ("User: A hypothesis in experimental.txt has now been repeatedly verified. "
         "What should happen?\n"
         "Assistant: Promote only the verified proposition to facts.txt while retaining "
         "its provenance. Do not move unrelated experimental material."),
        ("User: Does an event appearing in journal.txt automatically make it a fact?\n"
         "Assistant: No. journal.txt records chronological history. A proposition must "
         "be evaluated before promotion into facts.txt."),
        ("User: What is weights.txt?\n"
         "Assistant: weights.txt is a localized semantic token-importance ledger. "
         "Each named memory file has its own section, and words receive local weights "
         "that can differ across files. These are not neural-network parameters."),
        ("User: Can information later be reclassified between named memory files?\n"
         "Assistant: Yes. Post-training understanding may copy or promote specific "
         "entries into a better semantic destination while preserving provenance. "
         "The corresponding localized word weights are updated for the new destination."),
    ])
    return records


def is_hex_dump(text):
    """Detect Goddess Matrix offset/hex/ASCII training-data dump files."""
    return text.lstrip().startswith("# Goddess Matrix Training Data")


def decode_hex_dump(text):
    """
    Decode the Goddess Matrix hex dump format back into readable text.
    Format: offset  hex-bytes  |ascii|
    Falls back to the original text if the structure is not a valid dump.
    """
    hex_bytes = []
    for line in text.splitlines():
        if line.startswith("#") or not line.strip():
            continue
        parts = line.split("  ")
        if len(parts) >= 2:
            hex_part = parts[1].split("|")[0].strip()
            for byte_str in hex_part.split():
                try:
                    hex_bytes.append(int(byte_str, 16))
                except ValueError:
                    continue
    if not hex_bytes:
        return text
    try:
        return bytes(hex_bytes).decode("utf-8", errors="ignore")
    except Exception:
        return text

# =============================================================================
# PIXEL / IMAGE DECAY (multimodal ingestion from train_base_multimodal_decayv2)
# =============================================================================

def generate_pixel_decay_records(img_path, filename, decay_unit, decay_value, is_percentage):
    """
    Reduce an image to an RGB pixel grid at decreasing resolutions and emit
    each step as a training record in the IMAGE_START/IMAGE_END format the
    chat engine and knowledge engine already recognise.

    Decay modes:
        single : one step at 16×16 (or smaller if the source is tiny)
        char/word/allc/allw : dimensional decay 16×16 → 15×15 → … → 1×1

    The category tag (TINY/SMALL/MEDIUM/LARGE) is derived from the original
    pixel count so the model can learn size-appropriate treatment.
    """
    if not PIL_AVAILABLE:
        return []
    records = []
    try:
        with Image.open(img_path) as img:
            img  = img.convert("RGB")
            orig_w, orig_h = img.size
            pixels = orig_w * orig_h
            if   pixels < 10_000:   category = f"TINY_{orig_w}x{orig_h}"
            elif pixels < 250_000:  category = f"SMALL_{orig_w}x{orig_h}"
            elif pixels < 1_000_000: category = f"MEDIUM_{orig_w}x{orig_h}"
            else:                   category = f"LARGE_{orig_w}x{orig_h}"
            start_dim = min(16, max(orig_w, orig_h))
            if decay_unit == "single":
                resized   = img.resize((start_dim, start_dim), Image.Resampling.LANCZOS)
                pix_list  = list(resized.getdata())
                pixel_str = " ".join(f"[{r},{g},{b}]" for r, g, b in pix_list)
                records.append(
                    f"User: Analyze {filename} grid {start_dim}x{start_dim}\n"
                    f"Assistant: [SRC_CAT: {category}] [GRID: {start_dim}x{start_dim}] "
                    f"IMAGE_START {pixel_str} IMAGE_END"
                )
                write_progress(5, f"INGESTED (image): {filename}")
            else:
                for dim in range(start_dim, 0, -1):
                    resized   = img.resize((dim, dim), Image.Resampling.LANCZOS)
                    pix_list  = list(resized.getdata())
                    pixel_str = " ".join(f"[{r},{g},{b}]" for r, g, b in pix_list)
                    records.append(
                        f"User: Analyze {filename} grid {dim}x{dim}\n"
                        f"Assistant: [SRC_CAT: {category}] [GRID: {dim}x{dim}] "
                        f"IMAGE_START {pixel_str} IMAGE_END"
                    )
                write_progress(5, f"INGESTED (image): {filename} ({len(records)} dim steps)")
            print(f"  Image '{filename}': {len(records)} step(s) [{category}]")
    except Exception as exc:
        print(f"  [!] Image '{filename}' skipped: {exc}")
    return records


# =============================================================================
# HIERARCHICAL TRAINING / CROSS-SESSION CONTINUITY
# =============================================================================
TRAINING_CONTINUITY_DIR = os.path.join(SYSTEM_DIR, "training_continuity")
TRAINING_CONTINUITY_SESSIONS = os.path.join(TRAINING_CONTINUITY_DIR, "sessions.jsonl")
TRAINING_CONTINUITY_EVENTS = os.path.join(TRAINING_CONTINUITY_DIR, "events.jsonl")
try:
    os.makedirs(TRAINING_CONTINUITY_DIR, exist_ok=True)
except OSError:
    pass


def _continuity_append(path, obj):
    try:
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "a", encoding="utf-8") as fh:
            fh.write(json.dumps(obj, ensure_ascii=False, sort_keys=True) + "\n")
    except OSError:
        pass


def _continuity_token_ids(tokenizer, text):
    """Measurement/segmentation tokenizer path: no model forward pass occurs here."""
    try:
        return tokenizer(
            str(text), add_special_tokens=False, truncation=False,
            padding=False, verbose=False
        )["input_ids"]
    except TypeError:
        return tokenizer.encode(str(text), add_special_tokens=False)


def _continuity_decode(tokenizer, ids):
    try:
        return tokenizer.decode(
            list(ids), skip_special_tokens=False,
            clean_up_tokenization_spaces=False
        )
    except TypeError:
        return tokenizer.decode(list(ids), skip_special_tokens=False)


def _continuity_terms(text, limit=32):
    stop = {
        "this","that","with","from","have","what","when","then","they","their",
        "there","would","could","should","about","because","which","while","into",
        "user","assistant","system","text","file","source","window","training"
    }
    counts = {}
    for word in re.findall(r"[A-Za-z0-9_]{4,}", str(text).lower()):
        if word in stop:
            continue
        counts[word] = counts.get(word, 0) + 1
    return [w for w,_ in sorted(counts.items(), key=lambda kv: (-kv[1], kv[0]))[:limit]]


def _continuity_source_label(record_text, index):
    m = re.search(r"\[FILE:\s*([^\]]+)\]", str(record_text))
    if m:
        return m.group(1).strip()
    m = re.search(r"User:\s*Analyze\s+([^\n]+)", str(record_text))
    if m:
        return m.group(1).strip()[:180]
    return f"record-{index:06d}"


def _load_recent_training_sessions(limit=8):
    rows = []
    try:
        with open(TRAINING_CONTINUITY_SESSIONS, "r", encoding="utf-8", errors="ignore") as fh:
            for raw in fh:
                try:
                    item = json.loads(raw)
                except Exception:
                    continue
                if item.get("event") in {"SESSION_PREPARED", "SESSION_COMPLETE"}:
                    rows.append(item)
    except OSError:
        pass
    latest = {}
    order = []
    for item in rows:
        sid = item.get("session_id")
        if not sid:
            continue
        if sid not in latest:
            order.append(sid)
        latest[sid] = item
    return [latest[sid] for sid in order[-limit:]]


def _bounded_training_record(tokenizer, header, body_ids, max_tokens):
    """Serialize one observation window and guarantee it fits max_tokens."""
    header_ids = _continuity_token_ids(tokenizer, header)
    reserve = max(16, min(192, max_tokens // 8))
    body_budget = max(16, int(max_tokens) - len(header_ids) - reserve)
    chosen = list(body_ids[:body_budget])
    body = _continuity_decode(tokenizer, chosen)
    record = header + body + "\n[/SOURCE_WINDOW]"
    while len(chosen) > 16 and len(_continuity_token_ids(tokenizer, record)) > max_tokens:
        chosen = chosen[:-max(8, len(chosen)//32)]
        body = _continuity_decode(tokenizer, chosen)
        record = header + body + "\n[/SOURCE_WINDOW]"
    return record, len(chosen)


def _hierarchical_source_records(
    record_text, tokenizer, record_index, logical_window_tokens,
    batch_window_tokens, overlap_tokens=96
):
    ids = _continuity_token_ids(tokenizer, record_text)
    total = len(ids)
    if total <= batch_window_tokens:
        return [record_text], {
            "oversized": False, "source_tokens": total,
            "logical_parents": 1, "neural_windows": 1
        }

    source_label = _continuity_source_label(record_text, record_index)
    source_hash = hashlib.sha256(
        str(record_text).encode("utf-8", errors="ignore")
    ).hexdigest()
    logical_window_tokens = max(batch_window_tokens, int(logical_window_tokens))
    logical_payload = max(64, logical_window_tokens - 256)
    batch_window_tokens = max(64, int(batch_window_tokens))
    overlap_tokens = max(0, min(int(overlap_tokens), max(0, batch_window_tokens // 8)))

    parent_ranges = []
    pstart = 0
    while pstart < total:
        pend = min(total, pstart + logical_payload)
        parent_ranges.append((pstart, pend))
        pstart = pend

    out = [
        "[SOURCE_PRELUDE]\n"
        f"SOURCE_ID=sha256:{source_hash}\n"
        f"SOURCE_LABEL={source_label}\n"
        f"ORIGINAL_TOKEN_COUNT={total}\n"
        f"LOGICAL_PARENT_LIMIT={logical_window_tokens}\n"
        f"NEURAL_BATCH_LIMIT={batch_window_tokens}\n"
        f"LOGICAL_PARENT_COUNT={len(parent_ranges)}\n"
        "RULE=Every SOURCE_WINDOW belongs to the same original record. "
        "Window boundaries are navigation boundaries unless source semantics "
        "independently show completion. Bridges are derived navigation.\n"
        "[/SOURCE_PRELUDE]"
    ]

    neural_index = 0
    previous_global_end = None
    total_neural = 0
    for parent_index, (parent_start, parent_end) in enumerate(parent_ranges, 1):
        parent_ids = ids[parent_start:parent_end]
        local_cursor = 0
        local_window_no = 0
        while local_cursor < len(parent_ids):
            neural_index += 1
            local_window_no += 1
            global_start = parent_start + local_cursor
            header = (
                "[SOURCE_WINDOW]\n"
                f"SOURCE_ID=sha256:{source_hash}\n"
                f"SOURCE_LABEL={source_label}\n"
                f"LOGICAL_PARENT={parent_index}/{len(parent_ranges)}\n"
                f"NEURAL_WINDOW_INDEX={neural_index}\n"
                f"SOURCE_TOKEN_START={global_start}\n"
                "WINDOW_ROLE=OBSERVATION\n"
                "CONTENT_START\n"
            )
            rec, consumed = _bounded_training_record(
                tokenizer, header, parent_ids[local_cursor:], batch_window_tokens
            )
            if consumed <= 0:
                break
            global_end = min(parent_end, global_start + consumed)
            rec = rec.replace(
                "WINDOW_ROLE=OBSERVATION\n",
                f"SOURCE_TOKEN_END={global_end}\nWINDOW_ROLE=OBSERVATION\n"
            )
            if previous_global_end is not None:
                bridge_name = (
                    "PARENT_BRIDGE"
                    if local_window_no == 1 and parent_index > 1
                    else "SUBWINDOW_BRIDGE"
                )
                out.append(
                    f"[{bridge_name}]\n"
                    f"SOURCE_ID=sha256:{source_hash}\n"
                    f"FROM_SOURCE_TOKEN={previous_global_end}\n"
                    f"TO_SOURCE_TOKEN={global_start}\n"
                    f"FROM_WINDOW={neural_index-1}\n"
                    f"TO_WINDOW={neural_index}\n"
                    "RELATION=ordered continuation of the same original source; "
                    "the next observation may continue, qualify, contrast, or "
                    "complete the previous observation.\n"
                    "INTERPRETATION_STATUS=DERIVED_NAVIGATION\n"
                    f"[/{bridge_name}]"
                )
            out.append(rec)
            total_neural += 1
            previous_global_end = global_end
            if global_end >= parent_end:
                break
            local_cursor += max(1, consumed - overlap_tokens)

    out.append(
        "[SOURCE_END]\n"
        f"SOURCE_ID=sha256:{source_hash}\n"
        f"SOURCE_LABEL={source_label}\n"
        f"ORIGINAL_TOKEN_COUNT={total}\n"
        f"LOGICAL_PARENT_COUNT={len(parent_ranges)}\n"
        f"NEURAL_WINDOW_COUNT={total_neural}\n"
        "RELATION=All preceding windows and bridges belong to one original "
        "record. Intermediate boundaries were navigation boundaries; this marks "
        "the prepared end of the original record.\n"
        "[/SOURCE_END]"
    )
    return out, {
        "oversized": True,
        "source_tokens": total,
        "logical_parents": len(parent_ranges),
        "neural_windows": total_neural,
        "source_hash": source_hash,
        "source_label": source_label,
    }


def prepare_hierarchical_training_corpus(
    corpus, tokenizer, engine_name, logical_window_tokens, batch_window_tokens,
    decay_mode="", prior_session_limit=4
):
    """Translate oversized records and prepend cross-session navigation."""
    now = time.time()
    corpus_digest = hashlib.sha256()
    labels = []
    term_counts = {}
    for idx, record in enumerate(corpus):
        raw = str(record)
        corpus_digest.update(raw.encode("utf-8", errors="ignore"))
        corpus_digest.update(b"\0")
        labels.append(_continuity_source_label(raw, idx))
        for term in _continuity_terms(raw, 24):
            term_counts[term] = term_counts.get(term, 0) + 1

    unique_labels = sorted(set(labels))
    top_terms = [w for w,_ in sorted(term_counts.items(), key=lambda kv: (-kv[1], kv[0]))[:64]]
    seed = (
        f"{engine_name}|{now}|{os.getpid()}|{corpus_digest.hexdigest()}|"
        f"{logical_window_tokens}|{batch_window_tokens}"
    )
    session_id = (
        time.strftime("TS-%Y%m%d-%H%M%S") + "-" +
        hashlib.sha256(seed.encode("utf-8")).hexdigest()[:10]
    )

    prior = _load_recent_training_sessions(prior_session_limit)
    linked_prior = []
    translated = [
        "[SESSION_PRELUDE]\n"
        f"TRAINING_SESSION_ID={session_id}\n"
        f"ENGINE={str(engine_name).upper()}\n"
        f"ORIGINAL_RECORD_COUNT={len(corpus)}\n"
        f"CORPUS_DIGEST=sha256:{corpus_digest.hexdigest()}\n"
        f"LOGICAL_WINDOW_TOKENS={int(logical_window_tokens)}\n"
        f"NEURAL_BATCH_TOKENS={int(batch_window_tokens)}\n"
        f"DECAY_MODE={decay_mode or 'unspecified'}\n"
        "RULE=This run is one historical training session. It may continue or "
        "revise earlier sessions without replacing their records.\n"
        "[/SESSION_PRELUDE]"
    ]

    current_labels = set(unique_labels)
    current_terms = set(top_terms)
    for old in prior:
        old_id = old.get("session_id")
        if not old_id or old_id == session_id:
            continue
        shared_labels = sorted(current_labels & set(old.get("source_labels", [])))[:16]
        shared_terms = sorted(current_terms & set(old.get("semantic_terms", [])))[:24]
        if shared_labels or shared_terms or not linked_prior:
            linked_prior.append(old_id)
            translated.append(
                "[SESSION_BRIDGE]\n"
                f"FROM_SESSION={old_id}\n"
                f"TO_SESSION={session_id}\n"
                f"FROM_ENGINE={old.get('engine','UNKNOWN')}\n"
                f"TO_ENGINE={str(engine_name).upper()}\n"
                f"SHARED_SOURCE_LABELS={json.dumps(shared_labels, ensure_ascii=False)}\n"
                f"SHARED_SEMANTIC_TERMS={json.dumps(shared_terms, ensure_ascii=False)}\n"
                "RELATION=historical continuity candidate. Shared material may "
                "be continued, revised, contradicted, specialized, or unused.\n"
                "INTERPRETATION_STATUS=DERIVED_NAVIGATION\n"
                "[/SESSION_BRIDGE]"
            )

    oversized_count = 0
    logical_parent_count = 0
    neural_window_count = 0
    for idx, record in enumerate(corpus):
        prepared, info = _hierarchical_source_records(
            str(record), tokenizer, idx,
            logical_window_tokens=logical_window_tokens,
            batch_window_tokens=batch_window_tokens,
        )
        translated.extend(prepared)
        oversized_count += int(bool(info.get("oversized")))
        logical_parent_count += int(info.get("logical_parents", 0) or 0)
        neural_window_count += int(info.get("neural_windows", 0) or 0)

    translated.append(
        "[SESSION_END]\n"
        f"TRAINING_SESSION_ID={session_id}\n"
        f"ORIGINAL_RECORD_COUNT={len(corpus)}\n"
        f"PREPARED_RECORD_COUNT={len(translated)+1}\n"
        f"OVERSIZED_RECORDS_TRANSLATED={oversized_count}\n"
        f"LOGICAL_PARENT_COUNT={logical_parent_count}\n"
        f"NEURAL_WINDOW_COUNT={neural_window_count}\n"
        f"LINKED_PRIOR_SESSIONS={json.dumps(linked_prior)}\n"
        "RELATION=This ends the prepared corpus for this run, not the wider "
        "training history. Future sessions may bridge back to this session.\n"
        "[/SESSION_END]"
    )

    summary = {
        "event": "SESSION_PREPARED",
        "status": "PREPARED",
        "time": time.strftime("%Y-%m-%dT%H:%M:%S"),
        "epoch": now,
        "session_id": session_id,
        "engine": str(engine_name).upper(),
        "decay_mode": decay_mode,
        "corpus_digest": corpus_digest.hexdigest(),
        "original_record_count": len(corpus),
        "prepared_record_count": len(translated),
        "oversized_records_translated": oversized_count,
        "logical_parent_count": logical_parent_count,
        "neural_window_count": neural_window_count,
        "logical_window_tokens": int(logical_window_tokens),
        "batch_window_tokens": int(batch_window_tokens),
        "linked_prior_sessions": linked_prior,
        "source_labels": unique_labels[:512],
        "semantic_terms": top_terms,
    }
    _continuity_append(TRAINING_CONTINUITY_SESSIONS, summary)
    _continuity_append(TRAINING_CONTINUITY_EVENTS, summary)
    return translated, summary


def finalize_training_continuity_session(session_summary, status="COMPLETE", metrics=None):
    if not session_summary:
        return
    final = dict(session_summary)
    final.update({
        "event": "SESSION_COMPLETE" if status == "COMPLETE" else "SESSION_FINISHED",
        "status": status,
        "completed_time": time.strftime("%Y-%m-%dT%H:%M:%S"),
        "metrics": metrics or {},
    })
    _continuity_append(TRAINING_CONTINUITY_SESSIONS, final)
    _continuity_append(TRAINING_CONTINUITY_EVENTS, final)



# =============================================================================
# RICHER TEXT DECAY (line count + end-char metadata, semantic prefix embedding)
# =============================================================================

def generate_text_decay_records(text_path, filename, decay_unit, decay_value, is_percentage):
    """
    Extended text decay that embeds semantic role prefix, line count, and
    end-char/word-count metadata in each record — mirroring the richer format
    from train_base_multimodal_decayv2.py.

    Also handles Goddess Matrix hex dump files transparently.
    """
    records = []
    try:
        with open(text_path, "r", encoding="utf-8", errors="ignore") as f:
            raw = f.read().strip()
    except OSError:
        return records
    if not raw:
        return records

    # Decode hex dumps before training on them
    if is_hex_dump(raw):
        raw = decode_hex_dump(raw)

    spec       = semantic_spec(filename)
    role_pfx   = semantic_prefix(filename)
    role       = spec.get("role", "GENERAL_TEXT") if spec else "GENERAL_TEXT"
    update_gui_chat("SYS", f"training reads {filename} as {role}")

    if decay_unit == "single":
        records.append(
            f"User: Analyze {filename}\nAssistant: {role_pfx}"
            f"[FILE: {filename}] [MODE: SINGLE] TEXT_START {raw} TEXT_END"
        )
        print(f"  Text '{filename}': 1 step (single pass)")
        write_progress(5, f"INGESTED: {filename}")

    elif decay_unit == "char":
        total   = len(raw)
        step    = max(1, int(total * (decay_value / 100.0))) if is_percentage else decay_value
        for length in range(total, 0, -step):
            substr     = raw[:length]
            end_char   = raw[length - 1] if length > 0 else ""
            line_count = substr.count("\n") + 1
            records.append(
                f"User: Analyze {filename} length {length}\nAssistant: {role_pfx}"
                f"[FILE: {filename}] [CHAR_LEN: {length}/{total}] "
                f"[LINE_COUNT: {line_count}] [END_CHAR: '{end_char}'] "
                f"TEXT_START {substr} TEXT_END"
            )
        print(f"  Text '{filename}' ({total} chars): {len(records)} char steps")
        write_progress(5, f"INGESTED: {filename} ({len(records)} char steps)")

    elif decay_unit == "word":
        words = raw.split()
        total = len(words)
        step  = max(1, int(total * (decay_value / 100.0))) if is_percentage else decay_value
        for length in range(total, 0, -step):
            substr     = " ".join(words[:length])
            line_count = substr.count("\n") + 1
            records.append(
                f"User: Analyze {filename} words {length}\nAssistant: {role_pfx}"
                f"[FILE: {filename}] [WORD_LEN: {length}/{total}] "
                f"[LINE_COUNT: {line_count}] TEXT_START {substr} TEXT_END"
            )
        print(f"  Text '{filename}' ({total} words): {len(records)} word steps")
        write_progress(5, f"INGESTED: {filename} ({len(records)} word steps)")

    return records

# =============================================================================
# TRAINING MODE — Data decay and knowledge engine build
# =============================================================================

def select_native_device():
    """CUDA > MPS > CPU — any is a valid native backend."""
    if torch.cuda.is_available():
        return torch.device("cuda"), "cuda"
    if hasattr(torch.backends, "mps") and torch.backends.mps.is_available():
        return torch.device("mps"), "MPS"
    return torch.device("cpu"), "CPU"


# =============================================================================
# TRAINING MODE
# =============================================================================



# ── QWEN GENERATED MAP / CAPABILITY REFERENCE (v29) ─────────────────────────
# These files are generated by prepare_graph_data.py. Qwen reads them as bounded
# reference context; they are not blindly copied into model memory or replies.

# =============================================================================
# CURRENT LAUNCHER SELF-SOURCE INTROSPECTION (v0.1.43)
# =============================================================================
AITECH_LAUNCH_SCRIPT = os.environ.get("AITECH_LAUNCH_SCRIPT", "").strip()
AITECH_RUNNING_VERSION = os.environ.get("AITECH_VERSION", "").strip()
AITECH_RUNNING_DEVNAME = os.environ.get("AITECH_DEVNAME", "").strip()
AITECH_RUNNING_FILENAME = os.environ.get("AITECH_REVISION_FILENAME", "").strip()

def _aitech_self_question(text):
    q=(" "+str(text or "").lower()+" ")
    phrases=(
        " yourself"," about you"," what are you"," who are you"," what can you do",
        " your features"," your functionality"," your capabilities"," your version",
        " current version"," aitech version"," aitech script"," this script",
        " your source"," your code"," how do you "," how does aitech"," prog mode",
        " programmer mode"," standard mode"," stan mode"," sensory"," headset",
        " vision"," memory system"," training mode"," gguf"," configure<",
        " compile<"," build<"," test<"," list<"," who contributed"," contributor",
        " who made"," who added"," who implemented"," best help"," assistance order",
        " which llm"," ask for assistance"
    )
    return any(p in q for p in phrases)

def get_aitech_self_source_reference(query="", max_chars=12000):
    """Retrieve bounded evidence from the exact top-level AItech shell script that launched this runtime."""
    if not _aitech_self_question(query):
        return ""
    path=AITECH_LAUNCH_SCRIPT
    identity=(
        "[AItech CURRENT runtime self-source]\n"
        f"version={AITECH_RUNNING_VERSION or 'unknown'}\n"
        f"development_origin={AITECH_RUNNING_DEVNAME or 'unknown'}\n"
        f"canonical_filename={AITECH_RUNNING_FILENAME or 'unknown'}\n"
        f"launched_from={path or 'unavailable'}\n"
        "Authority: current launched source outranks archived/training revisions for claims about CURRENT functionality. "
        "Historical variants are ancestry/reference only.\n"
    )
    if not path or not os.path.isfile(path):
        return identity+"[Launcher source unavailable for scanning.]"
    try:
        source=Path(path).read_text(encoding="utf-8",errors="ignore")
    except OSError as exc:
        return identity+f"[Launcher source read failed: {exc}]"
    budget=max(1024,min(40000,int(max_chars)))
    header=source[:min(7000,budget//2)]
    words=[]
    for word in re.findall(r"[A-Za-z_][A-Za-z0-9_:+<>\-]{2,}",str(query or "").lower()):
        if word not in {"what","does","your","you","the","this","that","with","about","from","have","can","are","how","its"} and word not in words:
            words.append(word)
    windows=[]; seen=set(); low=source.lower(); radius=700
    for word in words[:12]:
        pos=0; hits=0
        while hits<3:
            at=low.find(word,pos)
            if at<0: break
            a=max(0,at-radius); b=min(len(source),at+radius); key=(a//300,b//300)
            if key not in seen:
                seen.add(key); windows.append(source[a:b])
            hits+=1; pos=at+len(word)
    result=identity+"\n--- current source header / feature index ---\n"+header
    if windows:
        result+="\n\n--- query-matched current-source windows ---\n"+"\n\n--- source window ---\n".join(windows)
    return result[:budget]

QWEN_MAP_REFERENCE_FILES = [
    ("library architecture", os.path.join(DATA_DIR, "alphabet", "library_architecture.txt")),
    ("token decomposition", os.path.join(DATA_DIR, "alphabet", "token_decomposition.txt")),
    ("intake policy", os.path.join(DATA_DIR, "alphabet", "intake_policy.txt")),
    ("world boundary", os.path.join(DATA_DIR, "alphabet", "world_boundary.txt")),
    ("IO economy", os.path.join(DATA_DIR, "alphabet", "io_economy.txt")),
    ("dgapi duality", os.path.join(DATA_DIR, "alphabet", "dgapi_duality.txt")),
    ("orchestrator admin", os.path.join(DATA_DIR, "alphabet", "orchestrator_admin.txt")),
    ("character catalog", os.path.join(DATA_DIR, "alphabet", "character_map.txt")),
    ("computation age", os.path.join(DATA_DIR, "alphabet", "computation_age.txt")),
    ("DGA evolving container", os.path.join(DATA_DIR, "alphabet", "dga_container.txt")),
    ("self tools / actions", os.path.join(DATA_DIR, "alphabet", "self_tools.txt")),
    ("operating modes", os.path.join(DATA_DIR, "alphabet", "operating_modes.txt")),
    ("interface relationships", os.path.join(DATA_DIR, "alphabet", "interface_relationships.txt")),
    ("environment", os.path.join(DATA_DIR, "alphabet", "environment_graph.txt")),
    ("standard / stan", os.path.join(DATA_DIR, "alphabet", "standard_mode.txt")),
    ("programmer / prog", os.path.join(DATA_DIR, "alphabet", "programmer_mode.txt")),
    ("memory semantics", os.path.join(DATA_DIR, "alphabet", "memory_semantics.txt")),
    ("gentext semantics", os.path.join(DATA_DIR, "alphabet", "gentext_semantics.txt")),
    ("triage semantics", os.path.join(DATA_DIR, "alphabet", "triage_semantics.txt")),
    ("model selector", os.path.join(DATA_DIR, "alphabet", "model_selector.txt")),
    ("plugin / trash", os.path.join(DATA_DIR, "alphabet", "plugin_system.txt")),
    ("hardware ledgers", os.path.join(DATA_DIR, "alphabet", "hardware_ledgers.txt")),
    ("IPC / daemon", os.path.join(DATA_DIR, "alphabet", "ipc_daemon.txt")),
    ("modality outputs", os.path.join(DATA_DIR, "alphabet", "modality_outputs.txt")),
    ("live training", os.path.join(DATA_DIR, "alphabet", "live_training.txt")),
    ("memory weights", os.path.join(DATA_DIR, "alphabet", "memory_weights.txt")),
    ("reclassification", os.path.join(DATA_DIR, "alphabet", "reclassification.txt")),
    ("system files", os.path.join(DATA_DIR, "alphabet", "system_files.txt")),
    ("developmental reasoning", os.path.join(DATA_DIR, "alphabet", "developmental_reasoning.txt")),
    ("input registers", os.path.join(DATA_DIR, "alphabet", "input_registers.txt")),
    ("linguistic scaffolding", os.path.join(DATA_DIR, "alphabet", "linguistic_scaffolding.txt")),
    ("school scaffolding", os.path.join(DATA_DIR, "alphabet", "school_scaffolding.txt")),
    ("source interpretation", os.path.join(DATA_DIR, "alphabet", "source_interpretation.txt")),
    ("training territory / includes", os.path.join(DATA_DIR, "alphabet", "training_territory.txt")),
    ("storage environment", os.path.join(DATA_DIR, "alphabet", "storage_environment.txt")),
    ("system interoperability", os.path.join(DATA_DIR, "alphabet", "system_interoperability.txt")),
    ("general topics", os.path.join(DATA_DIR, "alphabet", "general_topics.txt")),
    ("topic learning", os.path.join(DATA_DIR, "alphabet", "topic_learning.txt")),
    ("language forms", os.path.join(DATA_DIR, "alphabet", "language_forms.txt")),
    ("dimensional math", os.path.join(DATA_DIR, "num", "dimensional_math.txt")),
    ("dimensional shading", os.path.join(DATA_DIR, "hex", "dimensional_shading.txt")),
    ("multimodal sensory", os.path.join(DATA_DIR, "hexabet", "multimodal_sensory.txt")),
]

def get_qwen_map_reference(max_chars=None):
    """Return a bounded, provenance-labelled digest of generated AItech map TXT files."""
    if not QWEN_MAP_CONTEXT_ENABLED_CFG:
        return ""
    budget = int(max_chars or QWEN_MAP_CONTEXT_MAX_CHARS_CFG)
    budget = max(1024, min(131072, budget))
    existing = []
    for label, path in QWEN_MAP_REFERENCE_FILES:
        try:
            if os.path.isfile(path) and os.path.getsize(path) > 0:
                existing.append((label, path))
        except OSError:
            continue
    if not existing:
        return (
            "[AItech generated map reference unavailable: run prepare_graph_data.py "
            "or regenerate session.noq/data before relying on capability-map context.]"
        )

    # Fair-share the budget so multimodal_sensory.txt cannot crowd out environment,
    # memory, IPC, or training maps (and vice versa).
    per_file = max(256, budget // max(1, len(existing)))
    chunks = []
    used = 0
    for label, path in existing:
        remaining = budget - used
        if remaining <= 0:
            break
        take = min(per_file, remaining)
        try:
            with open(path, "r", encoding="utf-8", errors="ignore") as f:
                content = f.read(take)
        except OSError:
            continue
        if not content:
            continue
        rel = os.path.relpath(path, SESSION_DIR)
        block = f"\n--- MAP: {label} | {rel} ---\n{content.strip()}\n"
        if len(block) > remaining:
            block = block[:remaining]
        chunks.append(block)
        used += len(block)

    if not chunks:
        return ""
    header = _prompt_header(
        "QWEN_CAPABILITY_MAP",
        "Use the following generated AItech map data as bounded operational reference. "
        "Preserve provenance and distinguish AItech-native theory from external fact."
    )
    return f"{header}\n{''.join(chunks)}"

def get_qwen_runtime_config_reference():
    keys = [
        "QWEN_KOBOLDCPP_IP","QWEN_KOBOLDCPP_PORT","QWEN_OLLAMA_IP","QWEN_OLLAMA_PORT","QWEN_LMSTUDIO_IP","QWEN_LMSTUDIO_PORT","QWEN_SILLYTAVERN_IP","QWEN_SILLYTAVERN_PORT","QWEN_LOCAL_IP","QWEN_LOCAL_PORT",
        "SENSORY_LEFT_EAR_TCP_IP","SENSORY_LEFT_EAR_TCP_PORT","SENSORY_RIGHT_EAR_UDP_IP","SENSORY_RIGHT_EAR_UDP_PORT","SENSORY_MOUTH_HTTP_IP","SENSORY_MOUTH_HTTP_PORT",
        "VISION_LEFT_IMAGE_TCP_IP","VISION_LEFT_IMAGE_TCP_PORT","VISION_RIGHT_IMAGE_UDP_IP","VISION_RIGHT_IMAGE_UDP_PORT","VISION_IMAGE_OUTPUT_TCP_IP","VISION_IMAGE_OUTPUT_TCP_PORT","VISION_IMAGE_OUTPUT_UDP_IP","VISION_IMAGE_OUTPUT_UDP_PORT","VISION_VIDEO_HTTP_IP","VISION_VIDEO_HTTP_PORT",
        "VISION_IMAGE_TO_TEXT_CMD_LEFT","VISION_IMAGE_TO_TEXT_CMD_RIGHT","VISION_TEXT_TO_IMAGE_CMD_TCP","VISION_TEXT_TO_IMAGE_CMD_UDP","VISION_VIDEO_TO_TEXT_CMD_HTTP",
        "STANDARD_MODE_ENABLED","STANDARD_IMAGE_PROGRAM","STANDARD_VIDEO_PROGRAM","STANDARD_AUDIO_PROGRAM","STANDARD_STT_PROGRAM","STANDARD_TTS_PROGRAM","STANDARD_MEDIA_PROGRAM",
        "STANDARD_IMAGE_ENDPOINT","STANDARD_VIDEO_ENDPOINT","STANDARD_AUDIO_ENDPOINT","STANDARD_STT_ENDPOINT","STANDARD_TTS_ENDPOINT",
        "STANDARD_IMAGE_MODEL","STANDARD_VIDEO_MODEL","STANDARD_AUDIO_MODEL","STANDARD_STT_MODEL","STANDARD_TTS_MODEL",
        "STANDARD_IMAGE_COMMAND","STANDARD_VIDEO_COMMAND","STANDARD_AUDIO_COMMAND","STANDARD_STT_COMMAND","STANDARD_TTS_COMMAND","STANDARD_OUTPUT_DIR"]
    lines=["[AItech live routing configuration]"]
    for key in keys:
        value=str(PROMPT_CONFIG.get(key,"") or "").strip()
        if key=="STANDARD_MODE_ENABLED": value="1" if standard_mode_enabled else "0"
        if value: lines.append(f"{key} = {value}")
    if standard_disabled_programs:
        lines.append("STANDARD_DISABLED_PROGRAMS = "+",".join(sorted(standard_disabled_programs)))
    lines += ["STANDARD/STAN enabled permits configured external programs; disabled keeps native AItech first.", "A configured program name without a working adapter is metadata, not proof of generation.", "Programs in STANDARD_DISABLED_PROGRAMS failed or were missing during dependency health checks and must not be selected.", "Never report a generated file until the runtime returns a concrete successful path."]
    prog_reference=get_programmer_context_reference()
    if prog_reference:
        lines.append(prog_reference)
    return "\n".join(lines)


# ── QWEN LOCAL-KNOWLEDGE-SITE IDENTITY ───────────────────────────────────────
# Each locally reachable GGUF/backend is treated as a replaceable knowledge
# source, not as AItech's own identity.  A content hash is preferred when the
# runtime exposes a local GGUF path.  Otherwise an endpoint continuity key keeps
# sessions separated without pretending it is a model-file hash.
_LAST_QWEN_PROVENANCE = {}


def _load_qwen_sources():
    try:
        data = json.loads(Path(QWEN_SOURCES_PATH).read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {"sources": {}}
    except Exception:
        return {"sources": {}}


def _save_qwen_sources(data):
    try:
        tmp = QWEN_SOURCES_PATH + ".tmp"
        Path(tmp).write_text(json.dumps(data, indent=2, sort_keys=True), encoding="utf-8")
        os.replace(tmp, QWEN_SOURCES_PATH)
    except OSError:
        pass


def _qwen_endpoint_key(daemon):
    raw = f"{daemon.get('name')}|{daemon.get('host')}|{daemon.get('port')}|{QWEN_MODEL_NAME_CFG}"
    return "qwen-endpoint:" + hashlib.sha256(raw.encode("utf-8", errors="ignore")).hexdigest()


def _qwen_local_model_hash():
    candidate = str(QWEN_MODEL_NAME_CFG or "").strip()
    if candidate and os.path.isfile(candidate):
        return _sha256_file(candidate)
    return ""


def _parse_identity_report(report):
    fields = {}
    for line in str(report or "").splitlines():
        m = re.match(r"\s*(MODEL_NAME|MODEL_VERSION|MODEL_FAMILY|MODEL_REVISION)\s*=\s*(.*?)\s*$", line, re.I)
        if m:
            fields[m.group(1).upper()] = m.group(2).strip()
    joined = " ".join(fields.values()).strip().lower()
    anonymous = (not fields.get("MODEL_NAME")) or any(
        x in joined for x in ("anonymous", "unknown", "unspecified", "not sure", "cannot identify")
    )
    fields["IDENTITY_CLASS"] = "ANONYMOUS" if anonymous else (
        "PARTIAL" if not fields.get("MODEL_VERSION") and not fields.get("MODEL_REVISION") else "DECLARED"
    )
    return fields


def _probe_qwen_identity(daemon):
    """
    Ask a newly encountered backend how it identifies.  The answer is stored as
    SELF_REPORTED, never as stronger evidence than runtime metadata/hash.
    """
    prompt = (
        "AItech source-identity handshake. Reply with up to four plain lines and no prose:\\n"
        "MODEL_NAME=<name or ANONYMOUS>\\n"
        "MODEL_VERSION=<version or UNKNOWN>\\n"
        "MODEL_FAMILY=<family or UNKNOWN>\\n"
        "MODEL_REVISION=<revision/quantization/variant or UNKNOWN>"
    )
    try:
        if daemon.get("protocol") == "tcp-query":
            with socket.create_connection((daemon["host"], daemon["port"]), timeout=QWEN_HTTP_TIMEOUT_CFG) as sock:
                sock.sendall(("QUERY:" + prompt).encode("utf-8"))
                sock.settimeout(QWEN_HTTP_TIMEOUT_CFG)
                data = sock.recv(16384).decode("utf-8", errors="ignore")
                return data.strip()

        payload = json.loads(json.dumps(daemon.get("payload", {})))
        name = daemon.get("name")
        if name in ("KoboldCpp", "Ollama", "LM Studio"):
            payload["prompt"] = prompt
            if "max_length" in payload:
                payload["max_length"] = 96
            if "max_tokens" in payload:
                payload["max_tokens"] = 96
            if isinstance(payload.get("options"), dict):
                payload["options"]["num_predict"] = 96
        elif name == "SillyTavern":
            payload["messages"] = [{"role": "user", "content": prompt}]
            payload["max_tokens"] = 96
        req = urllib.request.Request(
            f"http://{daemon['host']}:{daemon['port']}{daemon['path']}",
            data=json.dumps(payload).encode("utf-8"),
            headers={"Content-Type": "application/json"},
        )
        with urllib.request.urlopen(req, timeout=QWEN_HTTP_TIMEOUT_CFG) as response:
            result = json.loads(response.read().decode("utf-8"))
        return daemon["extract"](result).replace("<|im_end|>", "").strip()
    except Exception:
        return ""


def ensure_qwen_source_identity(daemon, response_metadata=None):
    sources = _load_qwen_sources()
    table = sources.setdefault("sources", {})
    endpoint_id = _qwen_endpoint_key(daemon)
    existing = table.get(endpoint_id)
    now = time.strftime("%Y-%m-%dT%H:%M:%S")
    if existing:
        existing["last_seen"] = now
        table[endpoint_id] = existing
        _save_qwen_sources(sources)
        return existing

    report = _probe_qwen_identity(daemon)
    parsed = _parse_identity_report(report)
    content_hash = _qwen_local_model_hash()
    instance_id = (
        "gguf-sha256:" + content_hash
        if content_hash
        else endpoint_id
    )
    identity_class = parsed.get("IDENTITY_CLASS", "ANONYMOUS")
    collective = "ANONYMOUS_GGUF" if identity_class == "ANONYMOUS" else (
        parsed.get("MODEL_FAMILY") or parsed.get("MODEL_NAME") or "DECLARED_GGUF"
    )

    rec = {
        "source_id": endpoint_id,
        "model_instance_id": instance_id,
        "instance_id_basis": "GGUF_CONTENT_HASH" if content_hash else "ENDPOINT_CONTINUITY_KEY",
        "model_collective_id": collective,
        "identity_class": identity_class,
        "display_name": parsed.get("MODEL_NAME") or "ANONYMOUS",
        "version": parsed.get("MODEL_VERSION") or "UNKNOWN",
        "family": parsed.get("MODEL_FAMILY") or "UNKNOWN",
        "revision": parsed.get("MODEL_REVISION") or "UNKNOWN",
        "runtime_backend": daemon.get("name"),
        "runtime_host": daemon.get("host"),
        "runtime_port": daemon.get("port"),
        "runtime_configured_model": QWEN_MODEL_NAME_CFG,
        "self_report": report[:2000],
        "self_report_status": "SELF_REPORTED_BY_MODEL",
        "first_seen": now,
        "last_seen": now,
    }
    table[endpoint_id] = rec
    _save_qwen_sources(sources)
    _append_jsonl(QWEN_EVENTS_PATH, {"time": now, "event": "QWEN_SOURCE_FIRST_SEEN", **rec})
    return rec


def _extract_remote_model_provenance(text):
    """
    Qwen can preserve a second provenance hop when it consulted/relayed an
    online model.  The bridge prompt requests this envelope only when applicable.
    """
    pattern = re.compile(
        r"<AItechRemoteSource>\s*(.*?)\s*</AItechRemoteSource>", re.I | re.S
    )
    m = pattern.search(str(text or ""))
    if not m:
        return str(text or ""), {}
    fields = {}
    for line in m.group(1).splitlines():
        if "=" in line:
            k, v = line.split("=", 1)
            fields[k.strip().upper()] = v.strip()
    cleaned = pattern.sub("", str(text or "")).strip()
    return cleaned, {
        "origin_class": "QWEN_MEDIATED_ONLINE_LLM",
        "remote_provider": fields.get("REMOTE_PROVIDER", "UNKNOWN"),
        "remote_model": fields.get("REMOTE_MODEL", "UNKNOWN"),
        "remote_version": fields.get("REMOTE_VERSION", "UNKNOWN"),
        "remote_response_id": fields.get("REMOTE_RESPONSE_ID", "UNKNOWN"),
        "identity_confidence": "RELAY_DECLARED",
    }


def record_qwen_observation(identity, response_text, remote=None):
    global _LAST_QWEN_PROVENANCE
    remote = remote or {}
    encoding = unknown_character_encoding_map(response_text)
    event = {
        "time": time.strftime("%Y-%m-%dT%H:%M:%S"),
        "event": "QWEN_OBSERVATION",
        "origin_class": "QWEN_DERIVED" if not remote else remote.get("origin_class"),
        "qwen_source_id": identity.get("source_id"),
        "qwen_instance_id": identity.get("model_instance_id"),
        "qwen_collective_id": identity.get("model_collective_id"),
        "qwen_display_name": identity.get("display_name"),
        "qwen_revision": identity.get("revision"),
        "remote": remote,
        "response_sha256": hashlib.sha256(str(response_text).encode("utf-8", errors="ignore")).hexdigest(),
        "unrecognized_character_map": encoding,
    }
    _LAST_QWEN_PROVENANCE = event
    _append_jsonl(QWEN_EVENTS_PATH, event)
    return event


def qwen_last_provenance_context():
    if not _LAST_QWEN_PROVENANCE:
        return ""
    e = _LAST_QWEN_PROVENANCE
    return (
        "[QWEN_PROVENANCE]\\n"
        f"origin_class={e.get('origin_class')}\\n"
        f"qwen_source_id={e.get('qwen_source_id')}\\n"
        f"qwen_instance_id={e.get('qwen_instance_id')}\\n"
        f"qwen_collective_id={e.get('qwen_collective_id')}\\n"
        f"qwen_display_name={e.get('qwen_display_name')}\\n"
        f"qwen_revision={e.get('qwen_revision')}\\n"
        f"remote={json.dumps(e.get('remote',{}), sort_keys=True)}\\n"
        "[/QWEN_PROVENANCE]"
    )


def ping_qwen(prompt_text, as_archivist=False, explicit=False):
    """Scan Qwen/gateway endpoints unless developer STOP has frozen autonomous flow."""
    if developer_flow_paused and not explicit:
        return "[Qwen paused by developer STOP]"
    map_reference = get_qwen_map_reference()
    runtime_reference = get_qwen_runtime_config_reference()
    self_source_reference = get_aitech_self_source_reference(prompt_text, max_chars=16000)
    if runtime_reference:
        map_reference = (map_reference + "\n\n" + runtime_reference).strip()
    if self_source_reference:
        map_reference = (map_reference + "\n\n" + self_source_reference).strip()
    if as_archivist:
        prompt = prompt_text
        if map_reference:
            prompt += f"\n\n<AItechCapabilityReference>\n{map_reference}\n</AItechCapabilityReference>\n"
    else:
        system_header = _prompt_header(
            "QWEN_CORTEX",
            "You are Qwen, the logical Prefrontal Cortex of a dual-engine AI. Interpret the trainable model's abstract data and help manage semantic memory. "
            "Preserve source identity. If you relay or consult an online LLM, append an <AItechRemoteSource> block containing REMOTE_PROVIDER, REMOTE_MODEL, "
            "REMOTE_VERSION and REMOTE_RESPONSE_ID when known. Do not invent unknown identifiers."
        )
        system_context = system_header + "\n" + get_semantic_schema_prompt()
        if map_reference:
            system_context += f"\n\n<AItechCapabilityReference>\n{map_reference}\n</AItechCapabilityReference>"
        prompt = (
            f"<|im_start|>system\n{system_context}<|im_end|>\n"
            f"<|im_start|>user\n{prompt_text}<|im_end|>\n"
            "<|im_start|>assistant\n"
        )

    max_tokens = QWEN_ARCHIVIST_MAX_CFG if as_archivist else QWEN_RESPONSE_MAX_CFG
    daemons = [
        {
            "name": "KoboldCpp", "protocol": "http",
            "host": QWEN_KOBOLDCPP_IP_CFG, "port": QWEN_KOBOLDCPP_PORT_CFG,
            "path": "/api/v1/generate",
            "payload": {"prompt": prompt, "max_length": max_tokens, "temperature": QWEN_TEMPERATURE_CFG, "stop_sequence": ["<|im_end|>"]},
            "extract": lambda r: r["results"][0]["text"].strip(),
        },
        {
            "name": "Ollama", "protocol": "http",
            "host": QWEN_OLLAMA_IP_CFG, "port": QWEN_OLLAMA_PORT_CFG,
            "path": "/api/generate",
            "payload": {"model": QWEN_MODEL_NAME_CFG, "prompt": prompt, "stream": False, "raw": True, "options": {"temperature": QWEN_TEMPERATURE_CFG, "num_predict": max_tokens}},
            "extract": lambda r: r.get("response", "").strip(),
        },
        {
            "name": "LM Studio", "protocol": "http",
            "host": QWEN_LMSTUDIO_IP_CFG, "port": QWEN_LMSTUDIO_PORT_CFG,
            "path": "/v1/completions",
            "payload": {"prompt": prompt, "max_tokens": max_tokens, "temperature": QWEN_TEMPERATURE_CFG, "stop": ["<|im_end|>"]},
            "extract": lambda r: r["choices"][0]["text"].strip(),
        },
        {
            # SillyTavern is a gateway/front-end, so an open port alone does not
            # guarantee generation. This common backend route is attempted and
            # cleanly skipped if the user's SillyTavern setup expects another API.
            "name": "SillyTavern", "protocol": "http",
            "host": QWEN_SILLYTAVERN_IP_CFG, "port": QWEN_SILLYTAVERN_PORT_CFG,
            "path": "/api/backends/chat-completions/generate",
            "payload": {
                "messages": [
                    {"role": "system", "content": (
                        _prompt_header("QWEN_CORTEX", "You are Qwen, the logical Prefrontal Cortex of a dual-engine AI.")
                        + ("\n\n" + map_reference if map_reference else "")
                    )},
                    {"role": "user", "content": prompt_text},
                ],
                "model": QWEN_MODEL_NAME_CFG,
                "stream": False,
                "temperature": QWEN_TEMPERATURE_CFG,
                "max_tokens": max_tokens,
            },
            "extract": lambda r: (
                (r.get("choices") or [{}])[0].get("message", {}).get("content")
                or (r.get("choices") or [{}])[0].get("text")
                or r.get("response", "")
            ).strip(),
        },
        {
            # AItech's 5678 roommate is deliberately last: it is a raw TCP local
            # model fallback, not an external Qwen HTTP backend.
            "name": "AItech Local", "protocol": "tcp-query",
            "host": QWEN_LOCAL_IP_CFG, "port": QWEN_LOCAL_PORT_CFG,
        },
    ]

    scanned = []
    for daemon in daemons:
        host, port = daemon["host"], daemon["port"]
        scanned.append(f"{daemon['name']}={host}:{port}")
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as probe:
            probe.settimeout(QWEN_PORT_SCAN_TIMEOUT_CFG)
            if probe.connect_ex((host, port)) != 0:
                continue
        try:
            if daemon["protocol"] == "tcp-query":
                with socket.create_connection((host, port), timeout=QWEN_HTTP_TIMEOUT_CFG) as sock:
                    sock.sendall(("QUERY:" + prompt_text).encode("utf-8"))
                    sock.settimeout(QWEN_HTTP_TIMEOUT_CFG)
                    chunks = []
                    while True:
                        try:
                            part = sock.recv(4096)
                        except socket.timeout:
                            break
                        if not part:
                            break
                        chunks.append(part)
                        if sum(map(len, chunks)) >= 262144:
                            break
                    result = b"".join(chunks).decode("utf-8", errors="ignore").strip()
                    if result:
                        identity = ensure_qwen_source_identity(daemon)
                        clean_result, remote = _extract_remote_model_provenance(result)
                        record_qwen_observation(identity, clean_result, remote)
                        return clean_result
                continue

            url = f"http://{host}:{port}{daemon['path']}"
            req = urllib.request.Request(
                url,
                data=json.dumps(daemon["payload"]).encode("utf-8"),
                headers={"Content-Type": "application/json"},
            )
            with urllib.request.urlopen(req, timeout=QWEN_HTTP_TIMEOUT_CFG) as response:
                result = json.loads(response.read().decode("utf-8"))
                text = daemon["extract"](result).replace("<|im_end|>", "").strip()
                if text:
                    identity = ensure_qwen_source_identity(daemon, result)
                    clean_text, remote = _extract_remote_model_provenance(text)
                    record_qwen_observation(identity, clean_text, remote)
                    return clean_text
        except Exception as exc:
            print(f"  [Bridge Debug] {daemon['name']} at {host}:{port} is reachable but generation failed: {exc}")
            continue

    return "[Cloud/local agent unavailable on configured scan list: " + "; ".join(scanned) + "]"

def peek_oldest_swap_chunk(lines_to_read=None):
    if lines_to_read is None:
        lines_to_read = QWEN_SWAP_LINES_CFG
    """Reads the oldest N lines from the swap file without deleting them."""
    if not os.path.exists(SWAP_FILE):
        return None, None
    try:
        with open(SWAP_FILE, "r", encoding="utf-8") as f:
            lines = f.readlines()
        if not lines:
            return None, None
            
        chunk = lines[:lines_to_read]
        remaining = lines[lines_to_read:]
        
        # Clean the raw swap tokens back into readable text for Qwen
        cleaned_chunk = "".join(chunk).replace("[", "").replace("] ", "").replace("]\n", " ").replace("↵", "\n").strip()
        return (cleaned_chunk if cleaned_chunk else None), remaining
    except Exception:
        return None, None

def commit_swap_removal(remaining_lines):
    """Physically removes the processed lines from the swap file."""
    try:
        with open(SWAP_FILE, "w", encoding="utf-8") as f:
            f.writelines(remaining_lines)
    except Exception:
        pass

def process_swap_with_qwen():
    if developer_flow_paused or is_ponder_paused:
        return False
    oldest_data, remaining_lines = peek_oldest_swap_chunk()
    if not oldest_data:
        return False
        
    sys.stdout.write(f"\r\033[K[Archivist] Processing oldest swap data losslessly...\n")
    schema_str = "\n".join([f"- {f}: {s.get('role')} (Accepts: {s.get('accepts')})" for f, s in MEMORY_SEMANTICS.items()])
    
    # The prompt forces Qwen to "train" the text files losslessly. The role/header
    # itself is user-editable in dgapi/prompts.txt; dynamic schema and source data
    # remain assembled here so edits cannot accidentally erase the routing payload.
    archivist_header = _prompt_header(
        "SEMANTIC_ARCHIVIST",
        "You are the Semantic Archivist. Losslessly convert raw memory into human-readable semantic text records."
    )
    prompt = (
        f"<|im_start|>system\n{archivist_header}\n"
        "I will provide a chunk of raw, chaotic memory from the swap drive.\n"
        "Extract any coherent facts, decisions, definitions, or lore, and route them to the correct text 'model' using XML.\n\n"
        "Available Models:\n"
        f"{schema_str}\n"
        "- trash.xtx: UNRESOLVED ENTROPY (Accepts: Abstract mathematical noise or unresolved data that cannot be categorized. NEVER DELETE DATA. Route 'garbage' here.)\n\n"
        "Output format example:\n"
        '<file path="session.noq/dgapi/datas/facts_2.txt">The UMA limit is 8192 tokens.</file>\n'
        '<file path="session.noq/data/memory/trash.xtx">Uncategorizable noise: [eng] [D] to [Silicon]</file>\n'
        "You MUST encapsulate 100% of the input data into <file> tags. Lossless conversion is mandatory.<|im_end|>\n"
        f"<|im_start|>user\nAnalyze this raw swap data losslessly:\n{oldest_data}<|im_end|>\n"
        "<|im_start|>assistant\n"
    )
    
    qwen_reply = ping_qwen(prompt, as_archivist=True)
    
    sys.stdout.write(f"\r\033[K[Qwen -> Archivist] Routing data losslessly to Semantic Text Models:\n{qwen_reply[:150]}...\n")
    sys.stdout.flush()
    
    parse_and_render_response(qwen_reply)
    
    # Commit removal ONLY AFTER successful processing and writing
    commit_swap_removal(remaining_lines)
        
    return True

def save_definition(word, definition):
    global hm_points
    append_memory_file(
        DEFINITIONS_TXT,
        f"{word}: {definition}\n",
        what=f"definition of '{word}'",
        why="definitions.txt owns explicit concept-to-definition relationships"
    )
    
    # Reward with a deep-thinking point!
    hm_points += 1
    sys.stdout.write(f"\n[Economy] +1 Hm Point earned for defining '{word}'. (Hm Points: {hm_points})\n")
    sys.stdout.flush()

def save_state():
    state_data["confidence"] = confidence_map
    state_data["silence_points"] = silence_points
    state_data["neutral_points"] = neutral_points
    state_data["speak_points"] = speak_points
    state_data["no_points"] = no_points
    state_data["yes_points"] = yes_points
    state_data["hm_points"] = hm_points
    state_data["thought_seconds"] = thought_seconds
    state_data["context_size"] = context_size
    with open(CONF_LOG, "w", encoding="utf-8") as f: json.dump(state_data, f, indent=2)

def save_theory():
    with open(THEORY_JSON, "w", encoding="utf-8") as f: json.dump(theory_weights, f, indent=2)
    with open(THEORY_TXT, "w", encoding="utf-8") as f:
        for w, wt in sorted(theory_weights.items(), key=lambda x: x[1], reverse=True):
            f.write(f"{w}: {wt}\n")

def backup_existing_file(file_path):
    """Silently move an existing media file to a timestamped backup before overwriting it."""
    if os.path.exists(file_path):
        dir_name = os.path.dirname(file_path)
        base_name = os.path.basename(file_path)
        name, ext = os.path.splitext(base_name)
        backup_name = f"{name}_{int(time.time())}{ext}"
        backup_path = os.path.join(dir_name, backup_name)
        try:
            shutil.move(file_path, backup_path)
        except Exception: pass

def generate_wav_file(file_path, freqs, duration=1.0):
    backup_existing_file(file_path)
    sample_rate = 44100
    obj = wave.open(file_path, 'w')
    obj.setnchannels(1)
    obj.setsampwidth(2)
    obj.setframerate(sample_rate)
    if not freqs: freqs = [0]
    frames = []
    chunk_duration = duration / len(freqs)
    for freq in freqs:
        for i in range(int(sample_rate * chunk_duration)):
            value = int(32767.0 * math.sin(2.0 * math.pi * freq * i / sample_rate))
            frames.append(struct.pack('<h', value))
    obj.writeframes(b''.join(frames))
    obj.close()

def build_video_from_frames(pil_frames, file_name, counter):
    if FFMPEG_AVAILABLE:
        temp_dir = os.path.join(HEXABET_DIR, f"temp_frames_{counter}")
        os.makedirs(temp_dir, exist_ok=True)
        for i, frame in enumerate(pil_frames):
            frame.save(os.path.join(temp_dir, f"frame_{i:03d}.png"))
        file_path = os.path.abspath(f"{HEXABET_DIR}/{file_name}_{counter}.mp4")
        backup_existing_file(file_path)
        cmd = ["ffmpeg", "-y", "-framerate", "10", "-i", os.path.join(temp_dir, "frame_%03d.png"), "-c:v", "libx264", "-pix_fmt", "yuv420p", file_path]
        subprocess.run(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        shutil.rmtree(temp_dir)
        return file_path
    else:
        file_path = os.path.abspath(f"{HEXABET_DIR}/{file_name}_{counter}.gif")
        backup_existing_file(file_path)
        pil_frames[0].save(file_path, save_all=True, append_images=pil_frames[1:], duration=150, loop=0)
        return file_path

def auto_open_media(file_path, is_audio=False):
    """
    Open generated media with the host OS when a compatible native command is
    available. Failure is intentionally non-fatal because media display is an
    accessory to the model/runtime rather than part of model state.
    """
    if not os.path.exists(file_path): return
    try:
        system = platform.system()
        if system == "Darwin":
            command = ["afplay", file_path] if is_audio else ["open", file_path]
            subprocess.Popen(command, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        elif system == "Windows":
            os.startfile(file_path)
        else:
            if is_audio and shutil.which("aplay"):
                command = ["aplay", file_path]
            elif shutil.which("xdg-open"):
                command = ["xdg-open", file_path]
            else:
                return
            subprocess.Popen(command, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    except Exception:
        pass

def parse_and_render_response(response):
    global img_counter, aud_counter, vid_counter, txt_counter
    if "TEXT_START" in response and "TEXT_END" in response:
        char_len_match = re.search(r'\[CHAR_LEN:\s*(\d+)/(\d+)\]', response)
        print("\n--- TEXT ANALYSIS ---")
        if char_len_match: print(f"Length: {char_len_match.group(1)} / {char_len_match.group(2)}")

    # 1. Images
    if "IMAGE_START" in response and "IMAGE_END" in response:
        grid_match = re.search(r'\[GRID:\s*(\d+)x(\d+)\]', response)
        grid_cols = int(grid_match.group(1)) if grid_match else 4
        img_data = response.split("IMAGE_START")[1].split("IMAGE_END")[0]
        matches = re.findall(r'\[(\d+),\s*(\d+),\s*(\d+)\]', img_data)
        if matches:
            pixel_data = [(int(r), int(g), int(b)) for r, g, b in matches]
            expected_pixels = grid_cols * grid_cols
            if len(pixel_data) < expected_pixels: pixel_data += [(0,0,0)] * (expected_pixels - len(pixel_data))
            img = Image.new("RGB", (grid_cols, grid_cols))
            img.putdata(pixel_data[:expected_pixels])
            update_gui_ascii(img) # GUI CANVAS updater
            file_path = os.path.abspath(f"{OUTPUT_DIR}/output_{img_counter}.png")
            backup_existing_file(file_path)
            img.resize((256, 256), Image.Resampling.NEAREST).save(file_path)
            print(f"\n[Gallery] Option 1 Neural Image saved to: {file_path}")
            img_counter += 1
            auto_open_media(file_path)

    # 2. Audio
    if "AUDIO_START" in response and "AUDIO_END" in response:
        audio_data = response.split("AUDIO_START")[1].split("AUDIO_END")[0]
        matches = re.findall(r'(\d+)', audio_data)
        freqs = [int(f) for f in matches if 20 <= int(f) <= 20000] 
        file_path = os.path.abspath(f"{ALPHABET_DIR}/output_{aud_counter}.wav")
        generate_wav_file(file_path, freqs, duration=2.0)
        print(f"\n[Auditory Cortex] Option 1 Neural Audio saved to: {file_path}")
        aud_counter += 1
        auto_open_media(file_path, is_audio=True)

    # 3. Text output
    if "TEXT_BLOCK_START" in response and "TEXT_BLOCK_END" in response:
        txt_data = response.split("TEXT_BLOCK_START")[1].split("TEXT_BLOCK_END")[0].strip()
        file_path = os.path.abspath(f"{NUM_DIR}/output_{txt_counter}.txt")
        backup_existing_file(file_path)
        with open(file_path, "w", encoding="utf-8") as f: f.write(txt_data)
        print(f"\n[Text Cortex] Num Text saved to: {file_path}")
        update_gui_stats(100, "TEXT OUTPUT", f"Saved: {os.path.basename(file_path)}")
        txt_counter += 1

    # 4. Video
    if "VIDEO_START" in response and "VIDEO_END" in response:
        vid_data = response.split("VIDEO_START")[1].split("VIDEO_END")[0]
        frames_match = re.search(r'\[FRAMES:\s*(\d+)\]', vid_data)
        num_frames = int(frames_match.group(1)) if frames_match else 4
        matches = re.findall(r'\[(\d+),\s*(\d+),\s*(\d+)\]', vid_data)
        if matches:
            pixel_data = [(int(r), int(g), int(b)) for r, g, b in matches]
            pil_frames = []
            pixels_per_frame = 16
            for i in range(num_frames):
                start_idx = i * pixels_per_frame
                frame_pixels = pixel_data[start_idx:start_idx+pixels_per_frame]
                if len(frame_pixels) < pixels_per_frame: frame_pixels += [(0,0,0)] * (pixels_per_frame - len(frame_pixels))
                img = Image.new("RGB", (4, 4))
                img.putdata(frame_pixels)
                pil_frames.append(img.resize((256, 256), Image.Resampling.NEAREST))
            if pil_frames:
                threading.Thread(target=play_ascii_video, args=(pil_frames,), daemon=True).start()
                file_path = build_video_from_frames(pil_frames, "output", vid_counter)
                print(f"\n[Video Cortex] Option 1 Neural Video saved to: {file_path}")
                auto_open_media(file_path)
                vid_counter += 1
                
     # 5. Plugin Execution (Tool Cortex)
    plugin_matches = re.findall(r'\[EXECUTE:\s*([a-zA-Z0-9_.-]+)(?:\s+(.*?))?\]', response)
    for match in plugin_matches:
        p_name = match[0]
        p_args = match[1] if len(match) > 1 else ""
        
        res = execute_plugin(p_name, p_args)
        
        # Inject the result directly back into the live session history so she instantly remembers what the tool did
        global session_history
        log_entry = f"\n[System: Plugin '{p_name}' executed. Result:\n{res}]\n"
        session_history += log_entry
        
        print(f"  -> Plugin Result: {res[:100]}...")
        update_gui_chat("SYS", f"Plugin '{p_name}' returned data.")
        
        # Give her a massive resource reward for successfully using a tool
        global hm_points, thought_seconds
        hm_points += 2
        thought_seconds += 2   

    # 6. Autonomous Semantic Memory File Writing
    file_writes = re.findall(r'<file path="([^"]+)">\s*(.*?)\s*</file>', response, re.DOTALL | re.IGNORECASE)
    if file_writes:
        for file_path, content in file_writes:
            clean_path = file_path.strip()
            filename = os.path.basename(clean_path)

            # ── GENTEXT ROUTING ──────────────────────────────────────────────
            # If Qwen explicitly targeted a gentext/ path, write directly to
            # the dynamic store.  Named schema files are never reached this way.
            if "/gentext/" in clean_path or clean_path.startswith("gentext/"):
                _append_to_gentext(filename, content.strip())
                print(f"\n[Memory Router] Written to gentext: {filename}")
                update_gui_chat("SYS", f"Gentext write: {filename}")
                continue

            target_path = None
            for root_dir in [DATAS_DIR, VIRTUAL_DIR, MEMORY_DIR]:
                candidate = os.path.join(root_dir, filename)
                if os.path.exists(candidate) or filename in MEMORY_SEMANTICS:
                    target_path = candidate
                    break

            # If it's the trash file, route it accurately
            if filename == "trash.xtx":
                target_path = TRASH_XTX
            elif not target_path:
                # OLD + NEW CONTRACT:
                # Unknown filenames retain AItech-old's safe DATAS_DIR fallback.
                # AItech(3)'s triage scanner may later redistribute the content
                # or promote the useful filename into gentext.
                target_path = os.path.join(DATAS_DIR, filename)

            append_memory_file(target_path, f"\n{content.strip()}\n", what=f"autonomous classification", why="Automated routing")
            print(f"\n[Memory Router] Successfully routed data to {filename}")
            update_gui_chat("SYS", f"Routed to {filename}")

    # Every other action tag the model may emit. Runs after the <file path>
    # handling above, which is unchanged, so memory routing keeps its existing
    # behaviour and precedence.
    try:
        parse_and_execute_actions(response, "Model")
    except Exception as exc:
        print(f"\n[Action] dispatch failed: {exc}")

# ── MODEL ACTION SURFACE ──────────────────────────────────────────────────────
# The orchestrator driving a GGUF acts on six tags emitted by the model. This
# engine acted on two, <file path> and <progfile>, so the model could describe
# an action but never take one. The dispatchers below close that gap.
#
# Three rules hold throughout, and they are why this is safe to hand a small
# training model:
#
#   1. NOTHING RUNS WITHOUT CONSENT. Every dispatcher prints exactly what it is
#      about to do and waits for y. This follows the principle already stated in
#      scan_plugins: discovering a tool never grants it authority.
#   2. TRAINING AND RESPONSES STAY THE USER'S. No dispatcher chooses training
#      data, training settings, or what the model says. A tool that needs a
#      conversation asks for a MODE, and the mode runs here in this terminal on
#      the existing pinned-prompt display; nothing opens a window of its own and
#      nothing answers on the user's behalf.
#   3. NOTHING LEAVES THE WORLD SILENTLY. <exec dir> routes its directory through
#      confirm_external_write, so a target outside session.noq states its full
#      path and reason and waits, exactly as any other outside write does.
#
# Two of these replace capabilities that existed in the orchestrator only because
# a GGUF deployment had somewhere else to put them. Both are re-expressed as
# files inside session.noq rather than as reaching outward:
#
#   <note topic>   replaces the Companion notebook, which lives outside the world
#                  under Shared_Projects. Notes become topic(note).txt in the
#                  internal dgapi, beside the topic(memory).txt convention.
#   <daemon ...>   replaces the roomate socket IPC, which assumes a separate
#                  process to talk to. Reads become file reads of the ledgers the
#                  daemon already writes; commands become request markers in the
#                  same style as the existing trash_wake.request.


def _action_consent(summary_lines, question):
    """Print what is about to happen and require an explicit y.

    Reads inside the scroll region and returns the cursor there afterwards, the
    same way the chat loop does, so the pinned input box stays put and the user
    can still see what they are typing while output scrolls above it.
    """
    print("\n\033[1;33m[Action Request]\033[0m")
    for line in summary_lines:
        print(f"    {line}")
    try:
        sys.stdout.write(f"  {question} [y/N] ")
        sys.stdout.flush()
        answer = input("").strip().lower()
    except (EOFError, KeyboardInterrupt):
        print()
        answer = ""
    try:
        _move_to_scroll()
    except Exception:
        pass
    return answer in ("y", "yes")


def _self_tool_meta(tool_name):
    """Read a self-tool's .xtx sidecar. Missing keys fall back to safe defaults."""
    meta = {"mode": "capture", "timeout": 30, "description": ""}
    sidecar = os.path.join(SELF_TOOLS_DIR, f"{tool_name}.xtx")
    try:
        with open(sidecar, "r", encoding="utf-8", errors="ignore") as fh:
            for raw in fh:
                line = raw.strip()
                if not line or line.startswith("#") or "=" not in line:
                    continue
                k, v = line.split("=", 1)
                meta[k.strip().lower()] = v.strip()
    except OSError:
        pass
    try:
        meta["timeout"] = int(float(meta.get("timeout", 30)))
    except (TypeError, ValueError):
        meta["timeout"] = 30
    return meta


def _self_tool_names():
    """Every self-tool currently present, by name."""
    try:
        return sorted(f[:-5] for f in os.listdir(SELF_TOOLS_DIR) if f.endswith(".code"))
    except OSError:
        return []


# Mode switching happens INSIDE this terminal. AItech already changes mode on a
# short keyword -- prog, stan -- and already keeps the input box pinned at the
# bottom while output scrolls above it, so a tool that needs a conversation with
# the user needs no window of its own. A tool asks for a mode; the chat loop
# switches when the current turn finishes, and the user keeps typing where they
# were already typing.
_pending_mode_request = None


def _request_mode_switch(keyword, tool_name=""):
    """Queue an in-engine mode change for the chat loop to perform."""
    global _pending_mode_request
    _pending_mode_request = (str(keyword).strip().lower(), tool_name)
    return _pending_mode_request


def take_pending_mode_request():
    """Chat loop side: claim any queued mode change."""
    global _pending_mode_request
    pending, _pending_mode_request = _pending_mode_request, None
    return pending


def parse_aitech_commands(response, model_name="Model"):
    """<aitech tool="name">  -- run one of the model's own self-tools."""
    calls = re.findall(r'<aitech\s+tool="([^"]+)"\s*>', response, re.IGNORECASE)
    if not calls:
        return False
    available = _self_tool_names()
    requested, unknown = [], []
    for tool in calls:
        tool = tool.strip()
        (requested if tool in available else unknown).append(tool)
    for tool in unknown:
        print(f"\n[Self-Tool] '{tool}' is not present in plugins/self-tools/. "
              f"Available: {', '.join(available) or 'none'}")
    if not requested:
        return bool(unknown)
    lines = [f"{model_name} is requesting its own tooling:"]
    for tool in requested:
        meta = _self_tool_meta(tool)
        lines.append(f"  {tool}  [{meta['mode']}]  {meta.get('description','')}".rstrip())
    if not _action_consent(lines, "Run these self-tools?"):
        print("  [declined]")
        return True
    for tool in requested:
        meta = _self_tool_meta(tool)
        if str(meta.get("mode", "capture")).lower() == "mode":
            keyword = str(meta.get("keyword", "")).strip()
            if not keyword:
                print(f"  [{tool}] declares mode = mode but no keyword; nothing to switch to.")
                continue
            _request_mode_switch(keyword, tool)
            print(f"  [{tool}] queued mode switch: {keyword} "
                  f"(runs here in this terminal when this turn finishes)")
        else:
            print(execute_plugin(tool, timeout=meta["timeout"]))
        try:
            gui_self_tool_note(f"{tool} ({meta.get('mode','capture')})")
        except Exception:
            pass
    return True


def _resolve_store_path(name):
    """Resolve a bare memory filename to its real store path.

    Mirrors the routing the <file path> handler already uses, because
    reclassify_memory_entry passes its arguments to append_memory_file, which
    needs a directory: a bare filename would make os.makedirs("") throw.
    """
    filename = os.path.basename(str(name).strip())
    if filename == "trash.xtx":
        return TRASH_XTX
    for root_dir in [DATAS_DIR, VIRTUAL_DIR, MEMORY_DIR]:
        candidate = os.path.join(root_dir, filename)
        if os.path.exists(candidate):
            return candidate
    return os.path.join(DATAS_DIR, filename)


def parse_memory_reclassification(response, model_name="Model"):
    """<memory reclass="a.txt->b.txt" reason="...">content</memory>

    The reclassification map already teaches this capability. Until now the
    engine offered it only as a user-typed reclass command, so the model was
    taught something it had no way to invoke.
    """
    matches = re.findall(
        r'<memory\s+reclass="([^"]+)->([^"]+)"\s+reason="([^"]*)"\s*>(.*?)</memory>',
        response, re.DOTALL | re.IGNORECASE)
    if not matches:
        return False
    lines = [f"{model_name} proposes semantic-memory reclassification:"]
    for src, dst, reason, content in matches:
        preview = " ".join(content.split())[:70]
        lines.append(f"  {src.strip()} -> {dst.strip()}  ({reason.strip() or 'no reason given'})")
        lines.append(f"     {preview}{'...' if len(preview) == 70 else ''}")
    if not _action_consent(lines, "Allow these reclassifications?"):
        print("  [declined]")
        return True
    for src, dst, reason, content in matches:
        try:
            reclassify_memory_entry(_resolve_store_path(src), _resolve_store_path(dst),
                                    content.strip(),
                                    reason.strip() or "model-proposed reclassification")
            print(f"  [reclassified] {src.strip()} -> {dst.strip()}")
        except Exception as exc:
            print(f"  [reclass failed] {src.strip()} -> {dst.strip()}: {exc}")
    return True


def parse_exec_commands(response, model_name="Model"):
    """<exec dir="path">command</exec>  -- run a command in a stated directory."""
    calls = re.findall(r'<exec\s+dir="([^"]*)"\s*>\s*(.*?)\s*</exec>',
                       response, re.DOTALL | re.IGNORECASE)
    if not calls:
        return False
    approved = []
    for directory, command in calls:
        directory = (directory.strip() or ".")
        target = os.path.abspath(directory)
        # The world boundary applies to running a command somewhere just as it
        # applies to writing there: outside session.noq states path and reason.
        try:
            permitted = confirm_external_write(
                target, f"run a command requested by {model_name}: {' '.join(command.split())[:60]}")
        except Exception:
            permitted = False
        if permitted:
            approved.append((target, command.strip()))
        else:
            print(f"  [boundary] command in {target} was not permitted")
    if not approved:
        return True
    lines = [f"{model_name} is requesting command execution:"]
    for target, command in approved:
        lines.append(f"  in {target}")
        lines.append(f"     {' '.join(command.split())[:100]}")
    if not _action_consent(lines, "Execute these commands?"):
        print("  [declined]")
        return True
    for target, command in approved:
        try:
            result = subprocess.run(command, shell=True, cwd=target,
                                    capture_output=True, text=True, timeout=120)
            if result.stdout.strip():
                print(f"  [stdout]\n{result.stdout.strip()}")
            if result.stderr.strip():
                print(f"  [stderr]\n{result.stderr.strip()}")
        except Exception as exc:
            print(f"  [exec failed] {exc}")
    return True


def parse_note_commands(response, model_name="Model"):
    """<note topic="x">text</note>  -- a paraphrased note in the internal dgapi.

    This is the Companion notebook's role, kept inside the world. Notes land as
    topic(note).txt beside the topic(memory).txt counterparts, so self-authored
    material and absorbed material sit in the same place under the same naming.
    """
    notes = re.findall(r'<note\s+topic="([^"]+)"\s*>(.*?)</note>',
                       response, re.DOTALL | re.IGNORECASE)
    if not notes:
        return False
    written = []
    for topic, body in notes:
        safe = re.sub(r"[^A-Za-z0-9._-]+", "_", topic.strip()).strip("_")[:80] or "note"
        dest = os.path.join(INT_BOOKS_DIR, f"{safe}(note).txt")
        stamp = time.strftime("%Y-%m-%dT%H:%M:%S")
        try:
            tick = computation_now()
        except Exception:
            tick = 0
        try:
            os.makedirs(INT_BOOKS_DIR, exist_ok=True)
            with open(dest, "a", encoding="utf-8") as fh:
                fh.write(f"\n[NOTE | topic: {topic.strip()} | computation {tick} | {stamp}]\n")
                fh.write(body.strip() + "\n")
                fh.write("[/NOTE]\n")
            written.append(os.path.basename(dest))
        except OSError as exc:
            print(f"  [note failed] {topic.strip()}: {exc}")
    if written:
        print(f"\n[Internal Note] Recorded: {', '.join(written)}")
        update_gui_chat("SYS", f"Note recorded: {', '.join(written)}")
    return True


def parse_daemon_queries(response, model_name="Model"):
    """<daemon query="x"> and <daemon cmd="x">  -- daemon state, file-backed.

    The orchestrator reaches the daemon over a socket because it is a separate
    process. This engine IS the daemon side, so the same information is read
    from the ledgers the daemon already writes, and a command becomes a request
    marker in the same style as the existing trash_wake.request.
    """
    queries = re.findall(r'<daemon\s+query="([^"]+)"\s*>', response, re.IGNORECASE)
    commands = re.findall(r'<daemon\s+cmd="([^"]+)"\s*>', response, re.IGNORECASE)
    if not queries and not commands:
        return False

    sources = {
        "predictions": os.path.join(GPU_DIR, "predictions.txt"),
        "clutch": os.path.join(CPU_DIR, "kqkkqq.txt"),
        "administration": os.path.join(GPU_DIR, "administration.txt"),
        "computations": os.path.join(SYSTEM_DIR, "computations.txt"),
        "pending_writes": os.path.join(SYSTEM_DIR, "pending_external_writes.txt"),
    }
    for q in queries:
        key = q.strip().lower()
        path = sources.get(key)
        if not path:
            print(f"\n[Daemon] Unknown query '{q.strip()}'. "
                  f"Available: {', '.join(sorted(sources))}")
            continue
        if not os.path.isfile(path):
            print(f"\n[Daemon] {key}: no state recorded yet.")
            continue
        try:
            body = open(path, "r", encoding="utf-8", errors="ignore").read().strip()
        except OSError as exc:
            print(f"\n[Daemon] {key}: unreadable ({exc})")
            continue
        print(f"\n[Daemon: {key}]\n{body[:1200]}")

    if commands:
        lines = [f"{model_name} is requesting daemon signals:"]
        lines += [f"  {c.strip()}" for c in commands]
        if not _action_consent(lines, "Signal the daemon?"):
            print("  [declined]")
            return True
        for c in commands:
            safe = re.sub(r"[^A-Za-z0-9._-]+", "_", c.strip())[:60] or "request"
            marker = os.path.join(SYSTEM_DIR, f"{safe}.request")
            try:
                os.makedirs(SYSTEM_DIR, exist_ok=True)
                with open(marker, "w", encoding="utf-8") as fh:
                    fh.write(f"{time.time()}\n# requested by {model_name}\n")
                print(f"  [signalled] {os.path.basename(marker)}")
            except OSError as exc:
                print(f"  [signal failed] {c.strip()}: {exc}")
    return True


def parse_markdown_fallback(response, model_name="Model"):
    """Catch fenced code blocks when the model produced content but no tags.

    A small training model forgets the XML far more often than a large one, so
    without this its near-misses are silently discarded. Offers, never assumes.
    """
    blocks = re.findall(
        r'```(python|bash|sh|c|cpp|yaml|json|txt|text|md|markdown|html|js|css)\s*\n(.*?)\n```',
        response, re.DOTALL | re.IGNORECASE)
    if not blocks:
        return False
    ext_map = {"python": "py", "bash": "sh", "sh": "sh", "c": "c", "cpp": "cpp",
               "yaml": "yaml", "json": "json", "txt": "txt", "text": "txt",
               "md": "md", "markdown": "md", "html": "html", "js": "js", "css": "css"}
    lines = [f"{model_name} produced content without workspace tags:"]
    for lang, body in blocks:
        first = " ".join(body.split())[:60]
        lines.append(f"  {lang} block, {len(body)} chars: {first}...")
    lines.append(f"These would be saved under {os.path.relpath(GENERATED_INTAKE_DIR, BASE_DIR)}.")
    if not _action_consent(lines, "Save these blocks?"):
        print("  [discarded]")
        return True
    stamp = int(time.time())
    for idx, (lang, body) in enumerate(blocks, 1):
        ext = ext_map.get(lang.lower(), "txt")
        dest = os.path.join(GENERATED_INTAKE_DIR, f"untagged_{stamp}_{idx}.{ext}")
        try:
            os.makedirs(GENERATED_INTAKE_DIR, exist_ok=True)
            with open(dest, "w", encoding="utf-8") as fh:
                fh.write(body.strip() + "\n")
            print(f"  [saved] {os.path.basename(dest)}")
        except OSError as exc:
            print(f"  [save failed] {exc}")
    return True


def parse_and_execute_actions(response, model_name="Model"):
    """Dispatch every action tag in one model response.

    Ordering is deliberate: the tagged paths run first, and the markdown safety
    net only fires when none of them matched, so a well-formed response is never
    double-handled. Each dispatcher is independently guarded, so one failing or
    being declined never prevents the others.
    """
    handled = False
    for dispatch in (parse_aitech_commands, parse_memory_reclassification,
                     parse_exec_commands, parse_note_commands, parse_daemon_queries):
        try:
            handled = dispatch(response, model_name) or handled
        except Exception as exc:
            print(f"\n[Action] {dispatch.__name__} failed: {exc}")
    if not handled:
        try:
            handled = parse_markdown_fallback(response, model_name) or handled
        except Exception as exc:
            print(f"\n[Action] markdown fallback failed: {exc}")
    return handled


# ── SOURCE-SPECIFIC LEARNED NOTEBOOKS ───────────────────────────────────────
def _safe_source_notebook_name(filename):
    stem = Path(str(filename)).stem.lower()
    stem = re.sub(r"[^a-z0-9]+", "_", stem).strip("_")[:80] or "source"
    return f"learned_{stem}.txt"

def _record_source_notebook(filename, source_text, source_kind="Text Data", source_policy=None, source_record=None):
    """
    Create/update a source-specific gentext notebook.
    Source observations stay distinct from generalized facts and definitions.
    """
    if not str(source_text or "").strip():
        return ""

    notebook = _safe_source_notebook_name(filename)
    purpose = (
        f"Source-specific learned notebook for {filename}; preserves observations, "
        "later model interpretations, user-attributed interpretations, uncertainty, "
        "and passage references without treating them as universal facts."
    )
    keywords = [
        word for word in re.findall(r"[a-z0-9]{3,}", Path(str(filename)).stem.lower())
        if word not in {"txt", "md", "html", "htm"}
    ][:8]

    _register_gentext_file(
        notebook,
        "SOURCE_LEARNED_NOTEBOOK",
        purpose,
        keywords or ["source", "learned", "interpretation"],
    )

    policy = source_policy or {}
    state = policy.get("source_state", "LEGACY_NORMAL")
    mode = policy.get("mode", "TRAIN")
    source_id = (source_record or {}).get("source_id", "UNKNOWN")
    if mode == "TRAIN":
        excerpt = str(source_text).strip()[:1400]
    else:
        excerpt = "[WITHHELD_FROM_NOTEBOOK: reference/interpreter-only source]"
    entry = (
        "[SOURCE_INTAKE]\n"
        f"SOURCE_FILE={filename}\n"
        f"SOURCE_KIND={source_kind}\n"
        f"SOURCE_ID={source_id}\n"
        f"SOURCE_STATE={state}\n"
        f"SOURCE_MODE={mode}\n"
        f"EVIDENCE_CLASS={policy.get('evidence_class','NONE')}\n"
        f"EVIDENCE_CERTAINTY={policy.get('evidence_certainty','UNKNOWN')}\n"
        "STATUS=SCANNED_NOT_INTERPRETED_AS_UNIVERSAL_FACT\n"
        f"LINGUISTIC_FORM={classify_linguistic_form(source_text)}\n"
        f"COMPLEXITY_BAND={estimate_school_complexity(source_text)}\n"
        f"SOURCE_EXCERPT={excerpt}\n"
        "[/SOURCE_INTAKE]"
    )
    _append_to_gentext(notebook, entry)
    return notebook

def _recent_source_notebook_reference(max_chars=1800):
    """Return a bounded reference to the most recently written source notebook."""
    try:
        schema = _load_gentext_schema_safe()
        candidates = [
            (entry.get("last_written", ""), fname)
            for fname, entry in schema.get("files", {}).items()
            if entry.get("role") == "SOURCE_LEARNED_NOTEBOOK"
        ]
        if not candidates:
            return ""
        candidates.sort(reverse=True)
        fname = candidates[0][1]
        path = os.path.join(GENTEXT_DIR, fname)
        raw = Path(path).read_text(encoding="utf-8", errors="ignore").strip()
        if not raw:
            return ""
        return (
            f"[RECENT_SOURCE_NOTEBOOK file={fname}]\n"
            f"{raw[-max_chars:]}\n"
            "[/RECENT_SOURCE_NOTEBOOK]"
        )
    except Exception:
        return ""

def _append_qwen_source_interpretation(qwen_reply, abstract_thought):
    """Append wake:qwen interpretation to the current source notebook as provisional evidence."""
    ref = _recent_source_notebook_reference(max_chars=900)
    if not ref or not str(qwen_reply or "").strip():
        return
    match = re.search(r"\[RECENT_SOURCE_NOTEBOOK file=([^\]]+)\]", ref)
    if not match:
        return
    fname = match.group(1).strip()
    block = (
        "[WAKE_QWEN_INTERPRETATION]\n"
        f"SUBCONSCIOUS_SEED={str(abstract_thought).strip()[:500]}\n"
        f"QWEN_INTERPRETATION={str(qwen_reply).strip()[:1800]}\n"
        "EPISTEMIC_STATUS=PROVISIONAL\n"
        "NOTE=Model interpretation of source-related context; not an author statement or universal fact.\n"
        "[/WAKE_QWEN_INTERPRETATION]"
    )
    _append_to_gentext(fname, block)


# ── (memory) DERIVATION ───────────────────────────────────────────────────────
# When a user-presented file is absorbed from the external dgapi, an internal
# counterpart is created in the matching internal media folder under the SAME
# filename with a "(memory)" tag: sherlock.txt -> sherlock(memory).txt.
#
# The counterpart is the model's own interpretation, not a copy of the work. It
# opens with a DERIVED FROM QUOTED SOURCE header carrying whatever attribution
# the document actually stated -- copyright marks, author, title, production
# date, publisher, identifiers -- so the model can say where it learned a thing
# and can revise that interpretation through discussion with the user without
# losing the citation. Absent fields are recorded as UNKNOWN rather than guessed:
# under six-state reasoning, UNKNOWN is not NO.
_PROV_PATTERNS = [
    ("title",       [r'^\s*Title\s*[:\-]\s*(.+)$',
                     r'(?im)^\s*(?:The\s+)?Project\s+Gutenberg\s+(?:eBook|EBook|etext)\s+of\s+(.+?)\s*$']),
    ("author",      [r'^\s*(?:Author|By|Written\s+by)\s*[:\-]\s*(.+)$']),
    ("copyright",   [r'^\s*(.*(?:\u00a9|\(c\)|Copyright)\s+\d{3,4}.*)$']),
    ("date",        [r'^\s*(?:Release\s+Date|Published|Publication\s+Date|Production\s+Date|First\s+published)\s*[:\-]\s*(.+)$']),
    ("publisher",   [r'^\s*(?:Publisher|Published\s+by)\s*[:\-]\s*(.+)$']),
    ("identifier",  [r'^\s*(ISBN[\s:\-]*[\dXx\-]{9,})\s*$', r'^\s*(?:DOI)\s*[:\-]\s*(\S+)\s*$']),
    ("language",    [r'^\s*Language\s*[:\-]\s*(.+)$']),
]

def _extract_provenance(text, limit=8000):
    """Read attribution the document itself states. Never invent a field."""
    head = (text or "")[:limit]
    found = {}
    for field, pats in _PROV_PATTERNS:
        for pat in pats:
            m = re.search(pat, head, re.M) if pat.startswith('(?im)') is False else re.search(pat, head)
            if m:
                val = (m.group(1) or "").strip()
                if val and len(val) <= 300:
                    found[field] = val
                    break
    return found

def _memory_counterpart_path(src_folder, filename):
    """Internal (memory) path for an external file, or None if unmapped."""
    dest_root = INTERNAL_COUNTERPART.get(os.path.normpath(src_folder))
    if not dest_root:
        return None
    stem, ext = os.path.splitext(filename)
    if not ext:
        ext = ".txt"
    return os.path.join(dest_root, f"{stem}(memory){ext}")

def _write_memory_counterpart(src_folder, filename, text, media_desc):
    """Create the internal (memory) interpretation of an absorbed file.

    Returns the written path, or None when the source folder has no internal
    counterpart or the write fails. Never stores the source work whole: the body
    is derived observation, and the header is citation.
    """
    dest = _memory_counterpart_path(src_folder, filename)
    if not dest:
        return None
    prov = _extract_provenance(text)
    stamp = time.strftime("%Y-%m-%dT%H:%M:%S")
    header = [
        "[DERIVED FROM QUOTED SOURCE]",
        f"source_file    : {filename}",
        f"media_type     : {media_desc}",
        f"absorbed       : {stamp}",
        f"origin         : user-supplied intake via external dgapi",
    ]
    for field in ("title", "author", "copyright", "date", "publisher", "identifier", "language"):
        header.append(f"{field:<15}: {prov.get(field, 'UNKNOWN')}")
    header += [
        "retention      : derived interpretation only; the source work is not stored here",
        "revisable      : yes; interpretation may be revised through discussion with the user",
        "[/DERIVED FROM QUOTED SOURCE]",
        "",
    ]
    words = re.findall(r"[A-Za-z][A-Za-z'-]{2,}", text or "")
    freq = {}
    for w in (x.lower() for x in words):
        freq[w] = freq.get(w, 0) + 1
    top = sorted(freq.items(), key=lambda kv: (-kv[1], kv[0]))[:40]
    body = [
        "[STRUCTURE]",
        f"  characters={len(text or '')} words={len(words)} distinct_terms={len(freq)}",
        "",
        "[VOCABULARY] most frequent terms observed",
    ]
    body += [f"  {w} = {c}" for w, c in top] or ["  (none)"]
    body += [
        "",
        "[INTERPRETATION]",
        "  Not yet formed. This file is the working memory of the source: add",
        "  observations, relations and revised readings here as they are made.",
        "  Unresolved passages are queued separately in dgapi/overflow/.",
        "",
    ]
    try:
        os.makedirs(os.path.dirname(dest), exist_ok=True)
        with open(dest, "w", encoding="utf-8") as fh:
            fh.write("\n".join(header + body))
        return dest
    except OSError:
        return None



# ── DROPPED-SOURCE RECALL ─────────────────────────────────────────────────────
# When the user refers in chat to a file they dropped, the librarian should be
# able to answer from what it actually made of that file rather than from a
# vague memory of having seen it. This looks the reference up across both dgapi
# faces and returns a bounded context block: the quoted-source header, the
# interpretation so far, and where the original now sits.
#
# The original lives in external processed/ and the user may remove it from
# there whenever they like. That is expected, not an error: the (memory)
# counterpart and its citation are what persist, so recall keeps working on the
# interpretation alone and simply reports that the original is no longer filed.

# processed/ copies carry the prefixes added when they were moved out of the
# drop: "triaged_<stamp>_", an epoch stamp, or both.
_PROCESSED_PREFIX_RE = re.compile(r'^(?:triaged_[0-9T:\-\.]+_)?(?:\d{9,}_)?')

def _strip_processed_prefix(name):
    return _PROCESSED_PREFIX_RE.sub("", name) or name

def _memory_header_field(path, field, limit=4000):
    """Read one field out of a (memory) file's quoted-source header."""
    try:
        with open(path, "r", encoding="utf-8", errors="ignore") as fh:
            head = fh.read(limit)
    except OSError:
        return ""
    m = re.search(rf'^{re.escape(field)}\s*:\s*(.+)$', head, re.M)
    val = (m.group(1).strip() if m else "")
    return "" if val.upper() == "UNKNOWN" else val

def _processed_source_index():
    """Canonical source name -> its original, its (memory) file, and its media type."""
    index = {}
    media_roots = (
        (INT_BOOKS_DIR,  "Text Data"),
        (INT_IMAGES_DIR, "Visual Image Reference"),
        (INT_AUDIO_DIR,  "Auditory Sound Reference"),
        (INT_VIDEO_DIR,  "Motion Video Reference"),
    )
    for root, media in media_roots:
        if not os.path.isdir(root):
            continue
        try: entries = os.listdir(root)
        except OSError: continue
        for fn in entries:
            if "(memory)" not in fn:
                continue
            source_name = fn.replace("(memory)", "")
            key = os.path.splitext(source_name)[0].strip().lower()
            if not key:
                continue
            index[key] = {
                "name": source_name, "media": media,
                "memory": os.path.join(root, fn), "original": None,
            }
    if os.path.isdir(EXT_PROCESSED_DIR):
        try: entries = os.listdir(EXT_PROCESSED_DIR)
        except OSError: entries = []
        for fn in entries:
            base = _strip_processed_prefix(fn)
            key = os.path.splitext(base)[0].strip().lower()
            if not key:
                continue
            entry = index.setdefault(key, {
                "name": base, "media": "UNKNOWN", "memory": None, "original": None,
            })
            entry["original"] = os.path.join(EXT_PROCESSED_DIR, fn)
    return index

def _reference_hits(text, index):
    """Which indexed sources does this message refer to?

    Matches the filename stem, the full filename, or the title the document
    stated in its own header, so "the Sherlock Holmes book" resolves as readily
    as "sherlock.txt".
    """
    low = " " + (text or "").lower() + " "
    hits = []
    for key, entry in index.items():
        matched = False
        if len(key) >= 3 and key in low:
            matched = True
        elif entry["name"].lower() in low:
            matched = True
        elif entry.get("memory"):
            title = _memory_header_field(entry["memory"], "title")
            if title and len(title) >= 4 and title.lower() in low:
                matched = True
                entry["matched_title"] = title
        if matched:
            hits.append(entry)
    return hits

def recall_dropped_source(text, max_chars=1800, max_sources=2):
    """Context block for any dropped source the user just referred to."""
    try:
        index = _processed_source_index()
    except Exception:
        return ""
    if not index:
        return ""
    hits = _reference_hits(text, index)
    if not hits:
        return ""
    blocks = []
    for entry in hits[:max_sources]:
        lines = [f"\n[DROPPED SOURCE RECALL: {entry['name']}]"]
        if entry.get("memory") and os.path.isfile(entry["memory"]):
            try:
                body = open(entry["memory"], "r", encoding="utf-8", errors="ignore").read()
            except OSError:
                body = ""
            header = ""
            m = re.search(r'\[DERIVED FROM QUOTED SOURCE\](.*?)\[/DERIVED FROM QUOTED SOURCE\]', body, re.S)
            if m:
                header = m.group(1).strip()
                lines.append("[QUOTED SOURCE]\n" + header)
            interp = body[m.end():].strip() if m else body.strip()
            if interp:
                budget = max(200, max_chars - len(header))
                lines.append("[INTERPRETATION SO FAR]\n" + interp[:budget])
        else:
            lines.append("[QUOTED SOURCE] no (memory) counterpart was written for this source.")
        if entry.get("original") and os.path.isfile(entry["original"]):
            lines.append(f"[ORIGINAL] filed in the external dgapi processed folder as "
                         f"{os.path.basename(entry['original'])}.")
        else:
            lines.append("[ORIGINAL] no longer filed in processed; the user may have moved or "
                         "removed it. The interpretation and its citation above still stand.")
        lines.append("[/DROPPED SOURCE RECALL]")
        blocks.append("\n".join(lines))
    out = "\n".join(blocks)
    return out[:max_chars * max_sources]


# ── INTAKE PROCESSOR ──
def process_intake_files():
    new_knowledge = ""
    
    # The four main media types on the external side, plus the internal
    # deferred-training recovery folder.
    intake_map = {
        BOOKS_DIR: "Text Data",
        IMG_INTAKE_DIR: "Visual Image Reference",
        AUD_INTAKE_DIR: "Auditory Sound Reference",
        VID_INTAKE_DIR: "Motion Video Reference",
        GENERATED_INTAKE_DIR: "CNSL Deferred Training Recovery"
    }

    for folder, desc in intake_map.items():
        global session_history, speak_points
        if not os.path.exists(folder): continue
        for filename in os.listdir(folder):
            filepath = os.path.join(folder, filename)
            if os.path.isfile(filepath):
                print(f"\n[Sensory Intake] Reading {desc} from {filename}...")
                upload_event = record_context_event("FILE_UPLOAD", filename, {"path": filepath, "media_role": desc})
                source_policy = classify_source_use(filepath, filename)
                source_record = register_source_provenance(
                    filepath, source_policy, logical_name=filename, source_origin="external_dgapi"
                )
                record_context_event(
                    "FILE_ANALYSIS",
                    f"{filename}: state={source_policy.get('source_state')} mode={source_policy.get('mode')} "
                    f"evidence={source_policy.get('evidence_class')} license={source_policy.get('license_id') or 'UNKNOWN'}",
                    {"source_id": source_record.get("source_id"), "upload_event_id": upload_event.get("event_id")}
                )
                if filename.endswith((".txt", ".md", ".html", ".htm")):
                    try:
                        with open(filepath, "r", encoding="utf-8", errors="ignore") as f:
                            text = f.read().strip()
                            if text and source_policy.get("mode") == "TRAIN":
                                # Compatibility path: unmarked/user-curated and explicitly
                                # permitted material is handled exactly as before.
                                new_knowledge += f"\n[Archival Knowledge from {filename}]:\n{text}\n"
                        if text:
                            if source_policy.get("mode") == "TRAIN":
                                session_history += f"\n[Document Intake: {filename}]\n{text}\n"
                            else:
                                session_history += (
                                    f"\n[Reference-Only Intake: {filename}] "
                                    f"source_id={source_record.get('source_id')} "
                                    f"reason={source_policy.get('reason')}\n"
                                )
                            learned_notebook = _record_source_notebook(
                                filename, text, source_kind=desc,
                                source_policy=source_policy, source_record=source_record
                            )
                            if learned_notebook:
                                session_history += (
                                    f"\n[Source Notebook Created: {learned_notebook}] "
                                    "Source-specific observations and later interpretations remain separate from universal memory.\n"
                                )
                            # Internal (memory) counterpart: same filename plus a
                            # (memory) tag, in the mirrored internal media folder,
                            # opening with the attribution the document stated.
                            memory_file = _write_memory_counterpart(folder, filename, text, desc)
                            if memory_file:
                                session_history += (
                                    f"\n[Memory Counterpart Created: {os.path.basename(memory_file)}] "
                                    "Derived interpretation with a quoted-source header; the work itself is not stored.\n"
                                )
                            speak_points += 2
                            sys.stdout.write(
                                f"\n[Sensory Intake] Read {filename}. +2 Speak Points! "
                                f"(Total: {speak_points})\n"
                            )
                            sys.stdout.flush()
                    except Exception: pass
                else:
                    new_knowledge += (
                        f"\n[System Event: The AI was presented with a {desc} file named '{filename}'. "
                        f"Source state={source_policy.get('source_state')} mode={source_policy.get('mode')} "
                        f"evidence={source_policy.get('evidence_class')}. Contextualize this input without "
                        "assuming unobserved rights or identity.]\n"
                    )
                
                dest = os.path.join(PROCESSED_DIR, filename)
                if os.path.exists(dest): dest = os.path.join(PROCESSED_DIR, f"{int(time.time())}_{filename}")
                try: shutil.move(filepath, dest)
                except Exception: pass
                
    return new_knowledge

# ── DETERMINISTIC NPU INGESTION ──
def read_prediction_queue():
    """Parses the deterministic ledger produced by the Disk Orchestrator."""
    ledger_path = os.path.join(GPU_DIR, "predictions.txt")
    queue = []
    
    if os.path.exists(ledger_path):
        try:
            with open(ledger_path, "r", encoding="utf-8") as f:
                for line in f:
                    # Skip headers and empty lines
                    if line.startswith("###") or not line.strip():
                        continue
                    # Parse format: "1. filename.txt | Fate: Standard Sort"
                    parts = line.split("|")[0]
                    if ". " in parts:
                        filename = parts.split(". ", 1)[1].strip()
                        queue.append(filename)
        except Exception:
            pass
    return queue

def process_npu_queue():
    """
    Ingests files from the NPU securely, strictly following the 
    deterministic queue written by the background disk orchestrator.
    """
    new_knowledge = ""
    queue = read_prediction_queue()
    
    # Graceful degradation: If the queue exists, follow it exactly.
    if queue:
        for filename in queue:
            filepath = os.path.join(NPU_DIR, filename)
            if os.path.exists(filepath):
                sys.stdout.write(f"\r\033[K[NPU Engine] Ingesting sequenced tokens from {filename}...\n")
                sys.stdout.flush()
                try:
                    with open(filepath, "r", encoding="utf-8", errors="ignore") as f:
                        text = f.read().strip()
                        if text:
                            new_knowledge += f"\n[Sequenced NPU Knowledge: {filename}]\n{text}\n"
                    
                    # Move the file out of the NPU so it isn't read infinitely
                    dest = os.path.join(PROCESSED_DIR, filename)
                    shutil.move(filepath, dest)
                except Exception:
                    pass
    return new_knowledge

# ── CPU MANUAL CLUTCH (TRIPWIRE MONITOR) ──
def check_cpu_clutch():
    """Reads the CPU ledger to detect hardware faults or orchestrator hard-halts."""
    global is_ponder_paused, axed_flagged
    cpu_ledger = os.path.join(CPU_DIR, "kqkkqq.txt")
    
    if not os.path.exists(cpu_ledger):
        return
    
    try:
        with open(cpu_ledger, "r", encoding="utf-8") as f:
            lines = f.readlines()
            
        # Read from the bottom up to catch the most recent events
        for line in reversed(lines):
            if "[axed]" in line:
                if not getattr(sys.modules[__name__], 'axed_flagged', False):
                    sys.stdout.write(f"\r\033[K\n\033[0;31m[!] CPU CLUTCH DROP: {line.strip()}\033[0m\n")
                    sys.stdout.write("    Orchestrator tripped Dead Man's Switch. Suspending all background ponder/intake.\n")
                    sys.stdout.flush()
                    is_ponder_paused = True
                    globals()['axed_flagged'] = True  # Set flag so it doesn't spam the terminal every loop
                    update_gui_chat("SYS", "SECURITY HALT: CPU Ledger reports [axed].")
                break
    except Exception:
        pass

# ── CONTEXT CONSOLIDATION ENGINE ─────────────────────────────────────────────
def active_context_token_count():
    """
    Return the actual tokenizer length of the active session.

    WHY:
    Character count and model-token count are not equivalent. The automatic
    Wake trigger is defined in tokens so it corresponds to the model's context.
    """
    if not session_history:
        return 0
    return len(tokenizer.encode(session_history, add_special_tokens=False))


def mark_wake_consolidation_if_needed():
    """
    Mark context for the next Wake cycle once the active session passes 1536 tokens.

    CONTRACT:
    Crossing 1536 in NORMAL mode does not interrupt the user. The pending state
    survives until a true WAKE cycle gets a chance to consolidate it.
    """
    global wake_consolidation_pending
    token_count = active_context_token_count()

    if token_count >= WAKE_AUTO_CNSL_TOKENS:
        wake_consolidation_pending = True

    return token_count


def _write_cnsl_recovery(timestamp, reason, remaining_text, error_text):
    """
    Preserve material that could not be completed during the current retraining pass.

    HISTORY / DIRECTION:
    Recovery data is intentionally sent to dgapi/intake/generated instead of
    being discarded. process_intake_files() scans this directory on a later boot.
    """
    os.makedirs(GENERATED_INTAKE_DIR, exist_ok=True)
    recovery_path = os.path.join(
        GENERATED_INTAKE_DIR,
        f"cnsl_recovery_{timestamp}.txt"
    )

    with open(recovery_path, "w", encoding="utf-8") as f:
        f.write("[AItech CNSL RECOVERY DATA]\n")
        f.write(f"timestamp: {timestamp}\n")
        f.write(f"reason: {reason}\n")
        f.write(f"error: {error_text}\n")
        f.write("status: pending intake\n\n")
        f.write("[UNINTEGRATED_CONTEXT]\n")
        f.write(remaining_text)
        f.write("\n[/UNINTEGRATED_CONTEXT]\n")

    return recovery_path


def cnsl(reason="manual"):
    """
    CNSL — consolidate active context into durable training data and weights.

    Automatic use:
      Wake calls this after the session has crossed WAKE_AUTO_CNSL_TOKENS.

    Manual use:
      The user may enter `cnsl` at any time. Manual consolidation is allowed
      to work with larger chunks than the automatic Wake path.

    CONTRACT:
      1. Snapshot the complete active session before changing model weights.
      2. Save that snapshot as normal training data.
      3. Train the current writable model in-place across ALL snapshot chunks.
      4. Save the updated model only after the training pass.
      5. If a chunk cannot be completed, preserve the remaining material in
         dgapi/intake/generated for the next boot instead of deleting it.
      6. Active context is reduced only after durable preservation succeeds.
    """
    global session_history, wake_consolidation_pending

    if not cnsl_lock.acquire(blocking=False):
        return "[CNSL] Consolidation is already running."

    timestamp = time.strftime("%Y%m%d_%H%M%S")
    snapshot = session_history

    try:
        if not snapshot.strip():
            wake_consolidation_pending = False
            return "[CNSL] No active context to consolidate."

        encoded = tokenizer(
            snapshot,
            return_tensors="pt",
            add_special_tokens=False,
            truncation=False
        )["input_ids"][0]

        total_tokens = int(encoded.shape[0])
        chunk_size = (
            MANUAL_CNSL_CHUNK_TOKENS
            if reason == "manual"
            else AUTO_CNSL_CHUNK_TOKENS
        )

        # The complete source survives independently of the weight update.
        os.makedirs(TRAIN_DIR, exist_ok=True)
        training_path = os.path.join(
            TRAIN_DIR,
            f"cnsl_{timestamp}_{reason}.txt"
        )

        with open(training_path, "w", encoding="utf-8") as f:
            f.write("[AItech CNSL TRAINING DATA]\n")
            f.write(f"timestamp: {timestamp}\n")
            f.write(f"reason: {reason}\n")
            f.write(f"source_tokens: {total_tokens}\n")
            f.write(f"model_context_tokens: {MODEL_CONTEXT_TOKENS}\n")
            f.write(f"training_chunk_tokens: {chunk_size}\n\n")
            f.write(snapshot)

        update_gui_stats(
            5,
            "CNSL",
            f"Preserved {total_tokens} tokens → {os.path.basename(training_path)}"
        )
        update_gui_chat(
            "SYS",
            f"CNSL started ({reason}) | {total_tokens} tokens"
        )

        model.train()
        losses = []
        starts = list(range(0, total_tokens, chunk_size))

        for chunk_index, chunk_start in enumerate(starts):
            chunk = encoded[chunk_start:chunk_start + chunk_size]

            if chunk.shape[0] < 2:
                continue

            try:
                input_ids = chunk.unsqueeze(0).to(device)
                attention_mask = torch.ones_like(input_ids)
                labels = input_ids.clone()

                optimizer.zero_grad(set_to_none=True)
                outputs = model(
                    input_ids=input_ids,
                    attention_mask=attention_mask,
                    labels=labels
                )
                loss = outputs.loss
                loss.backward()
                optimizer.step()

                losses.append(loss.item())

                progress = 10 + int(
                    ((chunk_index + 1) / max(1, len(starts))) * 80
                )
                update_gui_stats(
                    progress,
                    "CNSL TRAINING",
                    f"Chunk {chunk_index + 1}/{len(starts)} | Loss: {loss.item():.4f}"
                )

            except Exception as exc:
                remaining_ids = encoded[chunk_start:]
                remaining_text = tokenizer.decode(
                    remaining_ids,
                    skip_special_tokens=False
                )
                recovery_path = _write_cnsl_recovery(
                    timestamp,
                    reason,
                    remaining_text,
                    f"{type(exc).__name__}: {exc}"
                )

                update_gui_stats(
                    0,
                    "CNSL DEFERRED",
                    f"Recovery queued: {os.path.basename(recovery_path)}"
                )
                update_gui_chat(
                    "SYS",
                    f"CNSL incomplete; deferred remainder to {recovery_path}"
                )

                # The raw training snapshot and recovery remainder both exist,
                # therefore active context remains untouched for a future retry.
                return (
                    f"[CNSL] Retraining stopped at chunk {chunk_index + 1}. "
                    f"Recovery queued: {recovery_path}"
                )

        # Save current learned state only after every selected chunk succeeded.
        model.save_pretrained(MODEL_PATH)
        _save_model_identity(MODEL_PATH)
        tokenizer.save_pretrained(MODEL_PATH)

        avg_loss = sum(losses) / max(1, len(losses))

        append_memory_file(
            CHAT_LOG,
            (
                f"\n[{time.strftime('%Y-%m-%dT%H:%M:%S')}] "
                f"CNSL COMPLETE | reason={reason} | tokens={total_tokens} "
                f"| chunks={len(losses)} | avg_loss={avg_loss:.4f} "
                f"| training_file={training_path}\n"
            ),
            what="context-consolidation event",
            why="journal.txt owns chronological records of model/session events"
        )

        # Context overflow becomes a transition from active memory into:
        # raw journal + reusable training data + current model weights.
        session_history = (
            f"[CNSL:{timestamp}] Prior active context consolidated into "
            f"training data and current model weights. "
            f"Source tokens: {total_tokens}. "
            f"Training file: {os.path.basename(training_path)}.\n"
        )
        wake_consolidation_pending = False

        update_gui_stats(
            100,
            "CNSL COMPLETE",
            f"{total_tokens} tokens | Avg Loss: {avg_loss:.4f}"
        )
        update_gui_chat(
            "SYS",
            f"CNSL complete | {total_tokens} tokens | {len(losses)} chunks"
        )

        return (
            f"[CNSL] Complete. {total_tokens} tokens consolidated across "
            f"{len(losses)} chunk(s) | Avg Loss: {avg_loss:.4f}"
        )

    finally:
        cnsl_lock.release()



# ── EGR ENTROPY VALVE ────────────────────────────────────────────────────────
# Recycles unresolved symbols/fragments from trash.xtx into a counted ledger.
# Ponder can later consume these fragments as mutation candidates instead of
# discarding them, preserving the uploaded script's "EGR valve" behavior while
# keeping v18's richer ponder state machine intact.
def process_egr_valve():
    if not os.path.exists(TRASH_XTX) or os.path.getsize(TRASH_XTX) == 0:
        return False
    try:
        with open(TRASH_XTX, "r", encoding="utf-8", errors="ignore") as f:
            content = f.read()
        if not content:
            return False

        match = re.search(r'\[(.*?)\]', content, re.DOTALL)
        if match:
            inner_text = match.group(1)
            remaining = content[match.end():]
        else:
            inner_text = content[0]
            remaining = content[1:]

        with open(TRASH_XTX, "w", encoding="utf-8") as f:
            f.write(remaining)

        if not inner_text:
            return False

        # Long unresolved fragments are represented compactly and reversibly as
        # their UTF-8 hex bytes in the ledger. Short fragments remain readable.
        if len(inner_text) >= 8:
            inner_text = inner_text.encode("utf-8", errors="ignore").hex().upper()

        char_key = f"[{inner_text}]"
        egr_data = {}
        if os.path.exists(EGR_LEDGER_JSON):
            try:
                with open(EGR_LEDGER_JSON, "r", encoding="utf-8") as f:
                    egr_data = json.load(f)
            except Exception:
                egr_data = {}

        egr_data[char_key] = egr_data.get(char_key, 0) + 1
        sorted_egr = {k: egr_data[k] for k in sorted(egr_data)}
        os.makedirs(os.path.dirname(EGR_LEDGER_JSON), exist_ok=True)
        with open(EGR_LEDGER_JSON, "w", encoding="utf-8") as f:
            json.dump(sorted_egr, f, indent=2)
        return True
    except Exception:
        return False


def drain_trash_to_egr(max_cycles=243):
    """
    Drain bounded unresolved entropy into the EGR ledger for a triggered WAKE pass.

    243 is intentionally both a safety bound and the native dimensional ceiling:
    one routing event can recycle a substantial batch without allowing malformed or
    externally-growing trash input to monopolize the runtime indefinitely. A
    remaining tail automatically causes another event below.
    """
    drained = 0
    for _ in range(max(1, int(max_cycles))):
        if not process_egr_valve():
            break
        drained += 1

    try:
        still_has_entropy = os.path.exists(TRASH_XTX) and os.path.getsize(TRASH_XTX) > 0
    except OSError:
        still_has_entropy = False

    if still_has_entropy:
        TRASH_WAKE_EVENT.set()
    return drained

def trash_size_bytes():
    """Return the current unresolved-entropy footprint without raising."""
    try:
        return os.path.getsize(TRASH_XTX) if os.path.exists(TRASH_XTX) else 0
    except OSError:
        return 0


def _drain_until_below(target_bytes, max_cycles=2430):
    """Recycle until trash is <= target_bytes or the bounded valve can no longer progress."""
    drained = 0
    previous = trash_size_bytes()
    for _ in range(max(1, int(max_cycles))):
        if previous <= max(0, int(target_bytes)):
            break
        if not process_egr_valve():
            break
        drained += 1
        current = trash_size_bytes()
        if current >= previous:
            break
        previous = current
    return drained


def _qwen_complexity_score(text):
    """
    Estimate structural thought complexity in [0,1] using only local text form.
    This is not epistemic quality: it measures length, lexical variety, nesting,
    punctuation/relations and structured-memory markup so WAKE:QWEN can choose
    how strongly to recycle unresolved entropy for this particular thought.
    """
    text = str(text or "")
    words = re.findall(r"[A-Za-z0-9_'-]+", text.lower())
    if not words:
        return 0.0
    unique_ratio = len(set(words)) / max(1, len(words))
    length_term = min(1.0, len(words) / 81.0)
    structure_hits = len(re.findall(r"[,:;()\[\]{}<>]|->|=>|\b(if|because|therefore|however|while|unless|and|or)\b", text, re.I))
    structure_term = min(1.0, structure_hits / 18.0)
    nesting_term = min(1.0, (text.count('<file') + text.count('[') + text.count('(')) / 9.0)
    return max(0.0, min(1.0, 0.30*length_term + 0.30*unique_ratio + 0.25*structure_term + 0.15*nesting_term))


def build_chat_compat_context(text, max_chars=2200):
    """Assemble the chat-compatibility context block for an autonomous turn.

    This is what separates CE from BE. BE is the BASIC ENGINE state: the
    sustained loop feeds the model a bare training-shaped prompt -- schema
    directive, "User: ... Assistant:" -- and takes back a raw response, which is
    exactly what a training engine should do and exactly what v0.1.58 did.

    CE is the COMPLETE / CHAT ENGINE state: the same sustained loop, but each
    autonomous turn is assembled the way a real chat turn is assembled, from the
    interpretation scaffold, the input registers, the internal cache state, the
    running self-source reference, and any dropped-source notebook the text
    touches. Those pieces were added after v0.1.58 for the user-facing chat path;
    CE is what lets the engine's own thinking use them too.

    Every piece is optional and every failure is swallowed: a missing or slow
    context source degrades CE toward BE rather than stopping the loop.
    """
    parts = []
    for producer in (
        lambda: build_interpretation_scaffold(text),
        lambda: build_input_register_state(text),
        lambda: check_internal_cache_state(text, max_chars=700),
        lambda: source_notebook_context_for_prompt(text, max_chars=900),
    ):
        try:
            piece = producer()
        except Exception:
            piece = ""
        if piece:
            parts.append(str(piece).strip())
    try:
        self_source = get_aitech_self_source_reference(text, max_chars=900)
    except Exception:
        self_source = ""
    if self_source:
        parts.append(
            "[CURRENT AItech self-source reference; use as authority for this running revision]\n"
            + self_source
            + "\n[/CURRENT AItech self-source reference]"
        )
    if not parts:
        return ""
    block = "\n".join(parts)
    if len(block) > max_chars:
        block = block[:max_chars]
    return "\n" + block + "\n"
def apply_trash_pressure_policy(ponder_engine, *, force=False, qwen_complexity=None, before_qwen_bytes=None):
    """
    Apply v21's mode-dependent entropy-size contract.

    NORMAL + idle: trash is actively drained toward zero so idle time cannot
    become an accumulation period.
    WAKE (normal): each maintenance pass must exert net-negative pressure.
    BE / CE: no automatic trash drain; generation is allowed to create
    unresolved entropy and therefore trash may grow. CE is the complete/chat
    form of the same sustained state, so it inherits the same contract: what
    differs between them is how a turn is assembled, not what it is permitted
    to leave behind.
    WAKE:QWEN: complexity selects decrease / hold / accumulation-permitted.
    """
    global current_mode, last_activity_time
    size_before = trash_size_bytes()
    dirty = TRASH_WAKE_EVENT.is_set()
    idle_for = max(0.0, time.time() - last_activity_time)
    idle_threshold = (60.0 - (getattr(ponder_engine, 'interest', 0.5) * 30.0)) / max(0.1, idle_speed_multiplier)

    # BE and CE are deliberately permissive: unresolved material is allowed to
    # build up while creative/autonomous generation is active. Clear the edge
    # notification without consuming the trash itself. CE is BE plus the
    # chat-compatibility layer, so it keeps BE's entropy contract unchanged.
    if current_mode in ("be", "ce"):
        if dirty:
            TRASH_WAKE_EVENT.clear()
        return {"mode":current_mode, "before":size_before, "after":trash_size_bytes(), "drained":0, "policy":"accumulate-permitted"}

    # WAKE:QWEN is handled after each Qwen thought when complexity is available.
    # Before that point, leave the size untouched so the thought process itself
    # can determine whether new unresolved material appears.
    if current_mode == "wake: qwen" and qwen_complexity is None:
        return {"mode":"wake:qwen", "before":size_before, "after":size_before, "drained":0, "policy":"await-complexity"}

    drained = 0
    policy = "hold"

    if current_mode == "wake: qwen":
        score = max(0.0, min(1.0, float(qwen_complexity or 0.0)))
        baseline = size_before if before_qwen_bytes is None else max(0, int(before_qwen_bytes))
        if score < 0.34:
            # Simple thought: aggressively resolve old entropy; force a decrease
            # relative to the pre-thought footprint whenever anything exists.
            target = max(0, min(size_before, baseline) - max(1, min(243, max(1, baseline // 8))))
            drained = _drain_until_below(target, max_cycles=243)
            policy = "decrease"
        elif score < 0.67:
            # Medium complexity: hold the pre-thought footprint when possible.
            # If Qwen routed additional unresolved material, recycle only enough
            # to return to the baseline; do not erase older unresolved context.
            if trash_size_bytes() > baseline:
                drained = _drain_until_below(baseline, max_cycles=243)
            policy = "hold"
        else:
            # Complex thought: unresolved branches are legitimate. Recycling is
            # deferred, so size may increase, remain constant, or later fall.
            policy = "accumulate-permitted"
        TRASH_WAKE_EVENT.clear()
        after = trash_size_bytes()
        update_gui_chat("SYS", f"WAKE:QWEN trash policy={policy} complexity={score:.2f} bytes {size_before}->{after}")
        return {"mode":"wake:qwen", "before":size_before, "after":after, "drained":drained, "policy":policy, "complexity":score}

    # Persistent WAKE in normal mode is a recycler: guarantee a lower target on
    # every dirty/forced pass, then ponder using what was transferred to EGR.
    if getattr(ponder_engine, "wake_mode", False) and current_mode == "normal":
        if size_before > 0:
            target = max(0, size_before - max(1, min(243, max(1, size_before // 6))))
            drained = _drain_until_below(target, max_cycles=243)
            policy = "net-negative"
        TRASH_WAKE_EVENT.clear()
        if drained > 0:
            ponder_engine.do_ponder(multiplier=max(1.0, float(resource_multiplier)))
        return {"mode":"wake", "before":size_before, "after":trash_size_bytes(), "drained":drained, "policy":policy}

    # NORMAL idle maintenance: once the user is genuinely idle, drain all
    # currently reachable entropy. Repeated background writes are therefore
    # countered on every tick instead of letting trash steadily grow.
    if current_mode == "normal" and not getattr(ponder_engine, "wake_mode", False) and idle_for >= idle_threshold:
        if size_before > 0:
            drained = _drain_until_below(0, max_cycles=2430)
            policy = "idle-zero-pressure"
        TRASH_WAKE_EVENT.clear()
        return {"mode":"idle", "before":size_before, "after":trash_size_bytes(), "drained":drained, "policy":policy}

    # AUTO keeps the existing active-generation behavior but does not inherit
    # BE's explicit permission to accumulate forever. Dirty trash is slowly
    # recycled so it remains bounded without imposing WAKE's strong decrease.
    if current_mode == "auto" and dirty and size_before > 0:
        drained = drain_trash_to_egr(max_cycles=1)
        TRASH_WAKE_EVENT.clear()
        return {"mode":"auto", "before":size_before, "after":trash_size_bytes(), "drained":drained, "policy":"bounded"}

    return {"mode":current_mode, "before":size_before, "after":trash_size_bytes(), "drained":0, "policy":"deferred"}


# ── PONDER ENGINE (SELF-DETERMINING REM CYCLE & MULTI-SENSORY) ──
class PonderEngine(threading.Thread):
    def __init__(self):
        super().__init__(daemon=True)
        self.is_pondering = False
        self.animating = False
        self.wake_mode = False
        self.interest = 0.5  

    def run(self):
        global last_activity_time, is_ponder_paused, current_mode, resource_multiplier, auto_timer_end, mode_history, wake_consolidation_pending, idle_speed_multiplier

        while True:
            time.sleep(1.0 / max(0.1, idle_speed_multiplier)) # stance-scaled base tick rate

            # TRASH -> WAKE RECYCLE:
            # This one-shot maintenance cycle is intentionally checked before the
            # ordinary ponder pause gate. `stop` pauses elective pondering/dreams,
            # but entropy routed to trash.xtx still receives its promised recycle
            # pass so trash never becomes a dead-end sink.
            cross_runtime_marker = os.path.join(SYSTEM_DIR, "trash_wake.request")
            if os.path.exists(cross_runtime_marker):
                try:
                    os.remove(cross_runtime_marker)
                except OSError:
                    pass
                TRASH_WAKE_REASON.append("cross-runtime trash routing")
                TRASH_WAKE_EVENT.set()

            # Apply size pressure continuously. The policy itself decides whether
            # the current mode should drain, hold, or permit accumulation.
            try:
                apply_trash_pressure_policy(self, force=TRASH_WAKE_EVENT.is_set())
            except Exception as exc:
                update_gui_chat("SYS", f"trash pressure policy failed: {exc}")

            # DEBUG / REVISIT:
            # If BE/AUTO appears inactive, first confirm this pause gate was not
            # intentionally set by "stop".
            if is_ponder_paused:
                continue

            # AUTO may be temporary. When its timer expires, return to the
            # previous mode instead of forcing NORMAL and losing mode history.
            if current_mode == "auto" and auto_timer_end > 0 and time.time() > auto_timer_end:
                current_mode = mode_history[-2] if len(mode_history) > 1 else "normal"
                auto_timer_end = 0.0
                sys.stdout.write(
                    f"\\r\\033[K[System] Auto duration expired. "
                    f"Returning to {current_mode.upper()} mode.\\n"
                )
                sys.stdout.flush()

            # WAKE AUTO-CONSOLIDATION:
            # If normal conversation crossed 1536 tokens before Wake began,
            # do not interrupt that conversation. The first true WAKE cycle
            # consumes the pending consolidation before ordinary pondering.
            #
            # BE/AUTO deliberately do not trigger this automatic path merely
            # because they reuse wake_mode internally; manual `cnsl` remains
            # available in every mode.
            if (
                self.wake_mode
                and current_mode == "normal"
                and (
                    wake_consolidation_pending
                    or active_context_token_count() >= WAKE_AUTO_CNSL_TOKENS
                )
            ):
                result = cnsl(reason="wake_auto")
                sys.stdout.write(f"\r\033[K\n{result}\n")
                sys.stdout.flush()
                time.sleep(1.0)
                continue

            # Resource allocation remains user-adjustable. BE/AUTO applies a
            # second 2x layer without destroying the stored base multiplier.
            active_multiplier = resource_multiplier
            if current_mode in ["be", "ce", "auto"]:
                # CE takes the same active layer as BE. It is the same sustained
                # state doing the same work; the difference is how a turn is
                # assembled, not how much of the machine it may use.
                active_multiplier *= 2.0

            initial_timeout = (60.0 - (self.interest * 30.0)) / max(0.1, idle_speed_multiplier)

            # WAKE, BE and AUTO bypass the normal inactivity threshold.
            is_active_mode = self.wake_mode or current_mode in ["be", "ce", "auto", "wake:qwen"]

            if is_active_mode or (time.time() - last_activity_time > initial_timeout):
                if not self.is_pondering:
                    self.is_pondering = True

                    mode_label = (
                        current_mode.upper()
                        if current_mode in ["be", "ce", "auto", "wake: qwen", "wake:qwen"]
                        else "WAKE STATE" 
                        if self.wake_mode
                        else "Subconscious"
                    )

                    sys.stdout.write(
                        f"\\r\\033[K\\n[{mode_label}] "
                        f"Alloc: {active_multiplier:.3f}x | "
                        f"Eagerness: {self.interest:.2f}...\\n"
                    )
                    sys.stdout.flush()

                    update_gui_stats(
                        int(self.interest * 100),
                        mode_label,
                        f"Mode: {current_mode.upper()} | Alloc: {active_multiplier:.3f}x"
                    )

                    # 4-Tier Finite State Engine
                    if current_mode == "wake: qwen":
                        # Interactive Inter-Chat
                        self.generate_qwen_consult()
                    elif self.wake_mode and current_mode == "normal":
                        # Archival Defragmenter (Lossless Processing)
                        processed = process_swap_with_qwen()
                        if not processed:
                            self.do_ponder(multiplier=active_multiplier)
                        else:
                            global hm_points
                            hm_points += 1 # Reward for archiving
                    elif current_mode in ["be", "ce", "auto"]:
                        # Self-Chat & Generation.
                        # BE = BASIC ENGINE: the bare training-shaped prompt and
                        # a raw response, unchanged from v0.1.58.
                        # CE = COMPLETE / CHAT ENGINE: the same cycle assembled
                        # through the chat-compatibility context, so the engine's
                        # own turns see what a user-facing turn sees.
                        self.do_ponder(multiplier=active_multiplier,
                                       chat_compat=(current_mode == "ce"))
                        if random.random() < 0.4:
                            gen_choice = random.choice([
                                self.generate_dream_image,
                                self.generate_dream_audio,
                                self.generate_dream_video,
                                self.generate_dream_text,
                            ])
                            gen_choice()
                    else:
                        # User Chat Pondering
                        self.do_ponder(multiplier=active_multiplier)

                    if random.random() < 0.3:
                        self.do_memory_defrag(multiplier=active_multiplier)

                    # v0.1.63: foreground input loop owns the editable You: prompt; async output must not redraw it.
                    sys.stdout.flush()

                    if is_active_mode:
                        time.sleep(1.0 / max(0.1, idle_speed_multiplier)) # stance-scaled sustained cycling
                    else:
                        sleep_time = max(
                            15.0,
                            min(60.0, 60.0 - (self.interest * 45.0))
                        )
                        time.sleep(sleep_time / max(0.1, idle_speed_multiplier))

                    self.is_pondering = False

    def _cache_animation_loop(self, mutated_str, prefix="[amdream cache]"):
        hex_chars = "0123456789ABCDEF"
        garbage_chars = "abcdefghijklmnopqrstuvwxyz0123456789@#$%&*?|"
        disp_len = min(30, len(mutated_str))
        while self.animating:
            hex_addr = "".join(random.choice(hex_chars) for _ in range(8))
            cache_noise = "".join(random.choice(garbage_chars) for _ in range(15))
            sys.stdout.write(f"\r\033[K{prefix} 0x{hex_addr} | {cache_noise} | {mutated_str[:disp_len]}...")
            sys.stdout.flush()
            time.sleep(0.07)

    def do_ponder(self, multiplier=1, chat_compat=False):
        # chat_compat=False is BE, the basic engine cycle exactly as it was.
        # chat_compat=True is CE, the same cycle with a chat-shaped prompt.
        # The default keeps every existing caller behaving identically.
        cpu_load = "Unknown"
        battery_level = "AC/Unknown"
        if PSUTIL:
            try:
                cpu_load = f"{psutil.cpu_percent()}%"
                if psutil.sensors_battery(): battery_level = f"{psutil.sensors_battery().percent}%"
            except: pass

        base_str = "what is the nature of aenglora"
        if last_prompt: base_str = last_prompt
            
        mutated_str = list(base_str)
        if len(mutated_str) > 3:
            idx = random.randint(0, len(mutated_str)-1)
            chosen_key = None
            if os.path.exists(EGR_LEDGER_JSON):
                try:
                    with open(EGR_LEDGER_JSON, "r", encoding="utf-8") as f:
                        egr_data = json.load(f)
                    available_keys = [k for k, v in egr_data.items() if v > 0]
                    if available_keys:
                        chosen_key = random.choice(available_keys)
                        inner_val = chosen_key[1:-1]
                        # A hex-encoded long fragment is deliberately injected as
                        # text; the dream engine can learn/reinterpret the pattern.
                        mutated_str[idx] = inner_val
                        egr_data[chosen_key] -= 1
                        if egr_data[chosen_key] <= 0:
                            del egr_data[chosen_key]
                        with open(EGR_LEDGER_JSON, "w", encoding="utf-8") as f:
                            json.dump({k: egr_data[k] for k in sorted(egr_data)}, f, indent=2)
                except Exception:
                    chosen_key = None
            if not chosen_key:
                mutated_str[idx] = random.choice('abcdefghijklmnopqrstuvwxyz')
        mutated_str = "".join(mutated_str)

        anim_prefix = "[HYPER-DREAM CACHE]" if multiplier > 1 else "[amdream cache]"
        log_prefix = "HYPER-PONDER CYCLE" if multiplier > 1 else "PONDER CYCLE"

        self.animating = True
        anim_thread = threading.Thread(target=self._cache_animation_loop, args=(mutated_str, anim_prefix), daemon=True)
        anim_thread.start()

        model.eval()
        t0 = time.time()
        max_toks = int(10 * multiplier)

        # Inject Memory Schema so the local model can categorize its dreams
        schema_directive = f"\n[System Directive: {get_semantic_schema_prompt()}]\n"

        # CE only: the chat-compatibility context. BE leaves this empty, so its
        # prompt is byte-for-byte what it has always been.
        chat_directive = ""
        if chat_compat:
            try:
                chat_directive = build_chat_compat_context(base_str)
            except Exception:
                chat_directive = ""

        b_in = tokenizer(f"{schema_directive}{chat_directive}User: {base_str}\nAssistant:", return_tensors="pt").to(device)
        with torch.no_grad():
            b_out = model.generate(**b_in, max_new_tokens=max_toks, pad_token_id=tokenizer.eos_token_id, do_sample=True, temperature=0.7)
        b_text = tokenizer.decode(b_out[0][b_in['input_ids'].shape[1]:], skip_special_tokens=True).strip()
        
        m_in = tokenizer(f"{schema_directive}{chat_directive}User: {mutated_str}\nAssistant:", return_tensors="pt").to(device)
        with torch.no_grad():
            m_out = model.generate(**m_in, max_new_tokens=max_toks, pad_token_id=tokenizer.eos_token_id, do_sample=True, temperature=0.7)
        m_text = tokenizer.decode(m_out[0][m_in['input_ids'].shape[1]:], skip_special_tokens=True).strip()
        
        # Generative Dream Logging (Visual & Auditory)
        v_in = tokenizer("User: Generate a brief, conceptual description of the visual scene in your current dream.\nAssistant:", return_tensors="pt").to(device)
        with torch.no_grad():
            v_out = model.generate(**v_in, max_new_tokens=15, pad_token_id=tokenizer.eos_token_id, do_sample=True, temperature=0.8)
        v_desc = tokenizer.decode(v_out[0][v_in['input_ids'].shape[1]:], skip_special_tokens=True).strip().replace('\n', ' ')

        a_in = tokenizer("User: Generate a brief description of the auditory soundscape or frequency in your current dream.\nAssistant:", return_tensors="pt").to(device)
        with torch.no_grad():
            a_out = model.generate(**a_in, max_new_tokens=15, pad_token_id=tokenizer.eos_token_id, do_sample=True, temperature=0.8)
        a_desc = tokenizer.decode(a_out[0][a_in['input_ids'].shape[1]:], skip_special_tokens=True).strip().replace('\n', ' ')
        
        t1 = time.time()
        calc_time = round(t1 - t0, 4)

        self.animating = False
        anim_thread.join()

        similarity = difflib.SequenceMatcher(None, b_text, m_text).ratio()
        self.interest = 1.0 - similarity

        # Update GUI with the current interest score (0 to 100)
        progress_val = int(self.interest * 100)
        update_gui_stats(progress_val, "PONDERING", f"Wake Mode: {self.wake_mode} | CPU: {cpu_load}") 

        clean_out = m_text.replace('\n', ' ')
        prefix_out = "[HYPER-DREAM]" if multiplier > 1 else "[amdream]"
        sys.stdout.write(f"\r\033[K{prefix_out} {mutated_str[:20]} -> {clean_out} [Interest: {self.interest:.2f}]\n")
        sys.stdout.flush()

        dream_log = (
            f"[{time.strftime('%Y-%m-%dT%H:%M:%S')}] {log_prefix}\n"
            f"  CPU Load: {cpu_load} | Battery: {battery_level} | Calc Time: {calc_time}s\n"
            f"  Base Prompt: '{base_str}' -> Result: '{b_text}'\n"
            f"  Mutated Prompt: '{mutated_str}' -> Result: '{m_text}'\n"
            f"  Delta Interest Score: {self.interest:.4f}\n\n"
        )
        
        append_memory_file(AMDREAM_TXT, dream_log, what="dream cycle record", why="amdream.txt owns ponder/dream process history")
        append_memory_file(IMAGES_TXT, f"[{time.strftime('%Y-%m-%dT%H:%M:%S')}] {log_prefix} VISUAL: {v_desc}\n", what="dream visual description", why="images.txt owns visual-generation and visual-reference events")
        append_memory_file(AUDIO_TXT, f"[{time.strftime('%Y-%m-%dT%H:%M:%S')}] {log_prefix} AUDIO: {a_desc}\n", what="dream auditory description", why="audio.txt owns auditory-generation and sound-reference events")
        
        # Parse for files in case the local model categorized its own dreams
        parse_and_render_response(m_text)

    def generate_dream_image(self):
        global img_counter
        grid_size = 16 
        pixels = []
        for _ in range(grid_size * grid_size):
            r = int(min(255, max(0, (self.interest * 255) + random.randint(-50, 50))))
            g = random.randint(0, 255)
            b = int(min(255, max(0, ((1.0 - self.interest) * 255) + random.randint(-50, 50))))
            pixels.append((r,g,b))
            
        img = Image.new("RGB", (grid_size, grid_size))
        img.putdata(pixels)
        update_gui_ascii(img) # GUI CANVAS updater
        file_path = os.path.abspath(f"{OUTPUT_DIR}/wake_dream_{img_counter}.png")
        backup_existing_file(file_path)
        img.resize((256, 256), Image.Resampling.NEAREST).save(file_path)
        print(f"\n[Gallery] Option 3 Wake Dream saved to: {file_path}")
        img_counter += 1
        append_memory_file(IMAGES_TXT, f"[{time.strftime('%Y-%m-%dT%H:%M:%S')}] WAKE COMMAND VISUAL EXPORT | Interest: {self.interest:.2f}\n", what="generated image event", why="images.txt owns visual-generation events")

    def generate_dream_audio(self):
        global aud_counter
        base_freq = 100 + (self.interest * 1200)
        freqs = [base_freq + random.randint(int(-50 * self.interest), int(50 * self.interest)) for _ in range(8)]
        file_path = os.path.abspath(f"{ALPHABET_DIR}/wake_dream_{aud_counter}.wav")
        generate_wav_file(file_path, freqs, duration=2.0)
        print(f"\n[Auditory Cortex] Wake Dream Audio (Alphabet) saved to: {file_path}")
        aud_counter += 1
        append_memory_file(AUDIO_TXT, f"[{time.strftime('%Y-%m-%dT%H:%M:%S')}] WAKE COMMAND AUDIO EXPORT | Interest: {self.interest:.2f}\n", what="generated audio event", why="audio.txt owns auditory-generation events")

    def generate_dream_video(self):
        global vid_counter
        grid_size = 16
        pil_frames = []
        num_frames = max(4, int(4 + (self.interest * 10)))
        for i in range(num_frames):
            pixels = []
            for _ in range(grid_size * grid_size):
                r = int(min(255, max(0, (self.interest * 255) + random.randint(-50, 50))))
                g = int(min(255, max(0, (i * (255/num_frames)) + random.randint(-20, 20))))
                b = int(min(255, max(0, ((1.0 - self.interest) * 255) + random.randint(-50, 50))))
                pixels.append((r,g,b))
            img = Image.new("RGB", (grid_size, grid_size))
            img.putdata(pixels)
            pil_frames.append(img.resize((256, 256), Image.Resampling.NEAREST))
        # Inside generate_dream_video or parse_and_render_response:
        threading.Thread(target=play_ascii_video, args=(pil_frames,), daemon=True).start()   
        file_path = build_video_from_frames(pil_frames, "wake_dream", vid_counter)
        print(f"\n[Video Cortex] Wake Dream Video (Hexabet) saved to: {file_path}")
        vid_counter += 1
        append_memory_file(VIDEO_TXT, f"[{time.strftime('%Y-%m-%dT%H:%M:%S')}] WAKE COMMAND VIDEO EXPORT | Interest: {self.interest:.2f} | Frames: {num_frames}\n", what="generated video event", why="video.txt owns temporal visual-generation events")

    def generate_dream_text(self):
        global txt_counter

        # BE/AUTO text generation is the text analogue of dream image/audio/video.
        # The generated fragment is saved to NUM_DIR and mirrored into textart so
        # the GUI middle panel can display it.
        t_in = tokenizer(
            "User: Write a short, abstract text fragment based on your current entropy state.\nAssistant:",
            return_tensors="pt"
        ).to(device)

        with torch.no_grad():
            t_out = model.generate(
                **t_in,
                max_new_tokens=TRAINING_PONDER_MAX_CFG,
                pad_token_id=tokenizer.eos_token_id,
                do_sample=True,
                temperature=0.7 + (self.interest * 0.5)
            )

        t_data = tokenizer.decode(
            t_out[0][t_in['input_ids'].shape[1]:],
            skip_special_tokens=True
        ).strip()

        file_path = os.path.abspath(f"{NUM_DIR}/wake_dream_{txt_counter}.txt")
        backup_existing_file(file_path)

        with open(file_path, "w", encoding="utf-8") as f:
            f.write(t_data)

        print(f"\n[Text Cortex] Wake Dream Text (Num) saved to: {file_path}")

        if 'TEXT_LOG_TXT' in globals():
            append_memory_file(
                TEXT_LOG_TXT,
                (
                    f"[{time.strftime('%Y-%m-%dT%H:%M:%S')}] "
                    f"WAKE COMMAND TEXT EXPORT | Interest: {self.interest:.2f}\n"
                ),
                what="generated text artifact event",
                why="text_logs.txt owns generated textual-output provenance"
            )

        write_text_view(
            "status",
            f"DREAM TEXT: wake_dream_{txt_counter}.txt",
            *t_data.split("\n")
        )
        txt_counter += 1

    def generate_qwen_consult(self):
        global session_history, hm_points
        qwen_trash_before = trash_size_bytes()
        
        # 1. The PyTorch Subconscious hallucinates a conceptual seed
        t_in = tokenizer("User: Write a short, abstract question based on your current entropy state.\nAssistant:", return_tensors="pt").to(device)
        with torch.no_grad():
            t_out = model.generate(
                **t_in,
                max_new_tokens=TRAINING_PONDER_MAX_CFG,
                pad_token_id=tokenizer.eos_token_id,
                do_sample=True,
                temperature=0.8 + (self.interest * 0.5)
            )

        abstract_thought = tokenizer.decode(t_out[0][t_in['input_ids'].shape[1]:], skip_special_tokens=True).strip()
        if not abstract_thought: return

        # 2. Tell the terminal what's happening
        sys.stdout.write(f"\r\033[K\n[Subconscious -> Qwen] Synthesizing thought: {abstract_thought[:50]}...\n")
        sys.stdout.flush()
        update_gui_chat("SYS", "Pinging Qwen (Inception Loop)")

        # 3. Ping Qwen via the port-scanning bridge
        # Calculate approximate word count to force Qwen to match the length
        thought_len = max(1, len(abstract_thought.split()))

        wake_qwen_header = _prompt_header(
            "WAKE_QWEN",
            "You are interpreting the trainable model's subconscious thought inside the wake:qwen inception loop."
        )
        source_notebook_reference = _recent_source_notebook_reference(max_chars=1600)
        prompt = (
            (f"{wake_qwen_header}\n\n{source_notebook_reference}\n\n"
             if source_notebook_reference else f"{wake_qwen_header}\n\n")
            + f"I calculated/hallucinated these characters/thoughts ({thought_len} words): '{abstract_thought}'.\n"
            "Analyze this. If it contains a factual deduction, a new definition, a decision, or an error diagnosis, "
            "use the <file> tag to write the structured data into the appropriate semantic memory .txt file.\n"
            "CRITICAL INSTRUCTION FOR NOISE/FRAGMENTS/REPETITION:\n"
            "If the thought is incomplete, corrupted, or nonsensical noise, DO NOT apologize or explain. "
            "If the thought contains highly repetitive words (e.g., repeating the same word 3+ times), interpret it as a playful attempt at a word game, poetry, or word association. "
            f"In all these cases, you must act as a linguistic mirror. Generate a response that is roughly the EXACT SAME LENGTH (around {thought_len} words). "
            "Interpret the chaotic or repetitive tokens and reword them into a simple, coherent foundational concept, a clever word game, or a rhyme. "
            "Model correct syntax, lateral thinking, and vocabulary at my level so I can learn from your example."
        )
        qwen_reply = ping_qwen(prompt)

        # 4. Display and inject into active PyTorch RAM so it learns from Qwen's logic
        sys.stdout.write(f"[GGUF(Qwen) -> NOQ(AI)] {qwen_reply}\n")
        sys.stdout.flush()
        update_gui_chat("QWEN", qwen_reply)

        interaction_log = f"\n[{time.strftime('%Y-%m-%dT%H:%M:%S')}] NOQ(subconscious): {abstract_thought}\nGGUF(Qwen) replied: {qwen_reply}\n"
        session_history += interaction_log
        
        hm_points += 1 # Reward the system for successfully communicating
        
        mark_wake_consolidation_if_needed()
        append_memory_file(CHAT_LOG, interaction_log, what="incepted conversational interaction", why="journal.txt logs interactions")
        append_memory_file(AMDREAM_TXT, interaction_log, what="subconscious bridge to qwen", why="amdream.txt owns ponder/dream history")
        
        # Parse Qwen's XML tags to orchestrate the semantic files.
        parse_and_render_response(qwen_reply)

        # Keep source-specific interpretation in its learned notebook unless a
        # separate semantic promotion is warranted by evidence or explicit action.
        _append_qwen_source_interpretation(qwen_reply, abstract_thought)

        # Complexity-sensitive entropy pressure: unlike plain WAKE or idle, the
        # inception loop is allowed to grow, shrink, or hold trash depending on
        # the structural complexity of this particular two-model thought.
        qwen_complexity = _qwen_complexity_score(abstract_thought + "\n" + qwen_reply)
        apply_trash_pressure_policy(
            self,
            force=True,
            qwen_complexity=qwen_complexity,
            before_qwen_bytes=qwen_trash_before,
        )

    def do_memory_defrag(self, multiplier=1):
        """
        Reorganize a chunk INSIDE its existing semantic store.

        HISTORY:
        Older code chose a random destination, which could turn journal material
        into dictionary/almanac content merely by chance. Named memory files are
        now treated according to their actual semantic purpose.
        """
        targets = [
            ENCYCLOPEDIA_TXT,
            DICTIONARY_TXT,
            DEFINITIONS_TXT,
            THESAURUS_TXT,
            ALMANAC_TXT,
            FACTS_TXT,
            DECISIONS_TXT,
            ERRORS_TXT,
            EXPERIMENTAL_TXT,
            RELIGION_TXT,
            PERSONA_TXT,
            CREATURES_TXT,
            CHAT_LOG,
        ]

        available = [f for f in targets if os.path.exists(f) and os.path.getsize(f) > 100]
        if not available: return

        source_file = random.choice(available)
        sem = memory_semantics(source_file)

        content = read_memory_file(
            source_file,
            what=f"{sem.get('role', 'memory')} chunk for reorganization",
            why=f"reorganize information while preserving {os.path.basename(source_file)} semantics"
        ).strip()

        chunk_size = int(300 * multiplier)
        if len(content) < 100: return

        start_idx = random.randint(0, max(0, len(content) - chunk_size))
        chunk = content[start_idx:start_idx+chunk_size]

        prefix_out = "[HYPER-DEFRAG]" if multiplier > 1 else "[amdream]"
        sys.stdout.write(
            f"\r\033[K{prefix_out} Reorganizing {os.path.basename(source_file)} "
            f"as {sem.get('role', 'its existing role')}...\n"
        )
        sys.stdout.flush()

        prompt = (
            f"User: Reorganize and clarify the following data without changing its "
            f"semantic category. This material belongs to {os.path.basename(source_file)}. "
            f"Purpose: {sem.get('purpose', 'preserve the existing file role')}. "
            f"Do not transform it into another kind of memory and do not invent facts. "
            f"Data: {chunk}\nAssistant:"
        )

        inputs = tokenizer(
            prompt,
            return_tensors="pt",
            truncation=True,
            max_length=MODEL_CONTEXT_TOKENS
        ).to(device)
        model.eval()

        max_toks = int(100 * multiplier)
        with torch.no_grad():
            outputs = model.generate(
                **inputs,
                max_new_tokens=max_toks,
                do_sample=True,
                temperature=0.7
            )

        refactored = tokenizer.decode(
            outputs[0][inputs['input_ids'].shape[1]:],
            skip_special_tokens=True
        ).strip()

        if len(refactored) > 10:
            tag = "HYPER_REFACTOR" if multiplier > 1 else "AMDREAM_REFACTOR"
            append_memory_file(
                source_file,
                f"\n\n[{tag} | Semantic reorganization]\n{refactored}\n",
                what=f"reorganized {sem.get('role', 'memory')} material",
                why=f"preserve and clarify the existing role of {os.path.basename(source_file)}"
            )

            append_memory_file(
                AMDREAM_TXT,
                (
                    f"[{time.strftime('%Y-%m-%dT%H:%M:%S')}] {tag}\n"
                    f"  File: {os.path.basename(source_file)}\n"
                    f"  Role: {sem.get('role', 'UNKNOWN')}\n"
                    f"  Reason: semantic reorganization without cross-file dumping\n"
                    f"  Original: {chunk[:50]}...\n"
                    f"  Refactored: {refactored[:50]}...\n\n"
                ),
                what="memory-reorganization event",
                why="amdream.txt owns ponder/dream/defrag process history"
            )

# ── IPC DAEMON ENGINE (EXTERNAL PROGRAM INTERFACE) ──
class DaemonEngine(threading.Thread):
    def __init__(self, host='127.0.0.1', port=5678):
        super().__init__(daemon=True)
        self.host = host
        self.port = port

    def run(self):
        server_socket = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        server_socket.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        try:
            server_socket.bind((self.host, self.port))
            server_socket.listen(5)
            # We don't print to stdout to avoid messing up the interactive prompt.
            while True:
                client_sock, addr = server_socket.accept()
                threading.Thread(target=self.handle_client, args=(client_sock,), daemon=True).start()
        except Exception as e:
            pass

    def handle_client(self, client_sock):
        global session_history
        try:
            data = client_sock.recv(4096).decode('utf-8').strip()
            if not data: return
            
            if data.startswith("QUERY:"):
                query = data[6:].strip()
                
                # 1. Announce Qwen's query to the terminal natively
                sys.stdout.write(f"\r\033[K\n[IPC SENSOR] Incoming transmission from Qwen:\nUser (Qwen): {query}\n")
                sys.stdout.flush()

                # Process inference silently in the background
                inputs = tokenizer(f"User: {query}\nAssistant:", return_tensors="pt").to(device)
                model.eval()
                with torch.no_grad():
                    outputs = model.generate(
                        **inputs, max_new_tokens=150, 
                        pad_token_id=tokenizer.eos_token_id, 
                        do_sample=True, temperature=0.7
                    )
                response = tokenizer.decode(outputs[0][inputs['input_ids'].shape[1]:], skip_special_tokens=True).strip()
                
                # 2. Print response and cleanly restore your input prompt
                sys.stdout.write(f"Assistant (Goddess): {response}\n")
                sys.stdout.flush()

                # 3. Push the interaction to the GUI logs
                update_gui_chat("QWEN", query)
                update_gui_chat("AI", response)

                # 4. Inject into her active session memory so she learns!
                interaction_log = f"\n[{time.strftime('%Y-%m-%dT%H:%M:%S')}] User (via IPC): {query}\nAssistant: {response}\n"
                session_history += interaction_log
                mark_wake_consolidation_if_needed()
                append_memory_file(CHAT_LOG, interaction_log, what="chronological interaction event", why="journal.txt owns chronological interactions and provenance") 

                # Push a notification to the GUI so you know a background program talked to the AI
                update_gui_chat("EXT", f"Query: {query[:20]}... -> {response[:30]}...")
                
                client_sock.sendall(response.encode('utf-8'))
            
            elif data.startswith("CMD:"):
                cmd = data[4:].strip().lower()
                if cmd == "wake":
                    ponder_thread.wake_mode = True
                    sys.stdout.write(f"\r\033[K\n[IPC SENSOR] Qwen triggered WAKE MODE.\n")
                    sys.stdout.flush()
                    client_sock.sendall(b"ACK: WAKE_MODE_ENABLED")
                elif cmd == "stats":
                    stats = f"Context Size: {context_size} | Ponder Eagerness: {ponder_thread.interest:.2f}"
                    client_sock.sendall(stats.encode('utf-8'))
                else:
                    client_sock.sendall(b"ERR: UNKNOWN_CMD")
            else:
                client_sock.sendall(b"ERR: PROTOCOL_MISMATCH (Use QUERY: or CMD:)")
        except Exception as e:
            pass
        finally:
            client_sock.close()

# Chat startup intentionally occurs inside run_chat_mode(), after all module
# state and runtime objects have been initialized.  Keeping executable startup
# out of module scope prevents use-before-definition failures during import.

#--recalls_tokens_to_context_from_swap.txt--
def memory_controller(current_input):
    """
    The Memory Management Unit: Actively scans for Page Faults (missing context).
    If a keyword is missing from RAM but exists in Swap, it pulls it back in.
    """
    global session_history, swap_token_counter
    
    tokens = tokenizer.encode(session_history, add_special_tokens=False)
    ram_usage = len(tokens)
    free_space = context_size - ram_usage
    
    if free_space > 20 and os.path.exists(SWAP_FILE) and current_input:
        
        # Extract meaningful keywords from the current prompt
        keywords = set(re.findall(r'\b[a-zA-Z]{5,}\b', current_input.lower()))
        missing_keys = [k for k in keywords if k not in session_history.lower()]
        
        if missing_keys:
            with open(SWAP_FILE, "r", encoding="utf-8") as f:
                swap_content = f.read()
            
            swapped_tokens = re.findall(r'\[(.*?)\]', swap_content)
            found_keys = [k for k in missing_keys if k in swap_content.lower()]
            
            if found_keys and swapped_tokens:
                # Find the most recent swap sector containing the missing data
                target_idx = -1
                for i in range(len(swapped_tokens) - 1, -1, -1):
                    if any(k in swapped_tokens[i].lower() for k in found_keys):
                        target_idx = i
                        break
                        
                if target_idx != -1:
                    pull_count = min(free_space, 150)
                    start_idx = max(0, target_idx - (pull_count // 2))
                    end_idx = min(len(swapped_tokens), start_idx + pull_count)
                    
                    pulled_tokens = swapped_tokens[start_idx:end_idx]
                    recovered_str = "".join([t.replace('↵', '\n') for t in pulled_tokens])
                    
                    # Splice the swap file back together
                    retained_swap = swapped_tokens[:start_idx] + swapped_tokens[end_idx:]
                    
                    # Inject the recovered memory into active RAM
                    session_history = f"\n[PAGE FAULT RECOVERY: '{found_keys[0]}']\n{recovered_str}\n" + session_history
                    
                    # Rewrite the disk using the rigid 4-token sector format
                    with open(SWAP_FILE, "w", encoding="utf-8") as f:
                        swap_token_counter = 0
                        for t in retained_swap:
                            f.write(f"[{t}] ")
                            swap_token_counter += 1
                            if swap_token_counter >= 4:
                                f.write("\n")
                                swap_token_counter = 0
                                
                    sys.stdout.write(f"\r\033[K[Memory Controller] PAGE FAULT: '{found_keys[0]}' recovered from swap.txt\n")
                    sys.stdout.flush()

#--sends_context_to_swap.txt--
def dynamic_pager():
    """
    Monitors the RAM (session_history). If the token count exceeds the 
    context_size limit, it physically pops the oldest tokens 1 by 1 
    and writes them to the swap drive in 4-token sectors.
    """
    global session_history, swap_token_counter
    
    # 1. Measure the physical RAM footprint
    tokens = tokenizer.encode(session_history, add_special_tokens=False)
    ram_usage = len(tokens)
    
    # 2. Check against the 8192 UMA limit
    if ram_usage > context_size:
        excess_count = ram_usage - context_size
        
        # 3. Slice the excess tokens from the oldest part of the memory
        paged_out_tokens = tokens[:excess_count]
        retained_tokens = tokens[excess_count:]
        
        # 4. Rebuild the active RAM with the surviving tokens
        session_history = tokenizer.decode(retained_tokens)
        
        # 5. Write the overflow to the SATA Hard Drive (swap.txt)
        with open(SWAP_FILE, "a", encoding="utf-8") as f:
            for token_id in paged_out_tokens:
                # Decode 1 token at a time
                token_str = tokenizer.decode([token_id])
                
                # Sanitize the output so raw line breaks don't ruin the 4-token grid
                clean_str = token_str.replace('\n', '↵').strip()
                if not clean_str:
                    clean_str = "[SPACE]"
                
                # Write 1 token to the disk
                f.write(f"[{clean_str}] ")
                swap_token_counter += 1
                
                # Format into 4-token disk sectors (lines)
                if swap_token_counter >= 4:
                    f.write("\n")
                    swap_token_counter = 0
                    
        sys.stdout.write(f"\r\033[K[SMC Pager] Paged out {excess_count} tokens to swap.txt\n")
        sys.stdout.flush()


class CompressedTokenizerAdapter:
    """Persistent, deterministic lossy token-ID compression for k-scale models.

    The base GPT-2 tokenizer remains intact on disk. Source IDs that exceed the
    reduced model vocabulary are folded into a compact ID space. Special token
    IDs are reserved at the top of that space so EOS/PAD/BOS cannot collide
    with ordinary folded tokens. Because many source IDs can map to one compact
    ID, decoding uses a deterministic representative and is necessarily lossy.

    IMPORTANT FOR FUTURE REVISIONS:
    This adapter is part of the model format whenever compression is enabled.
    Do not train with compressed IDs and later load the checkpoint with a raw
    tokenizer; always reload aitech_token_compression.json with the checkpoint.
    """
    METADATA_NAME = "aitech_token_compression.json"

    def __init__(self, base_tokenizer, target_vocab_size, special_source_ids=None):
        object.__setattr__(self, "base", base_tokenizer)
        target_vocab_size = int(target_vocab_size)
        source_special = sorted(set(int(x) for x in (special_source_ids or base_tokenizer.all_special_ids)))
        # Leave a useful ordinary-ID region even if many special tokens exist.
        min_vocab = max(128, len(source_special) + 32)
        if target_vocab_size < min_vocab:
            raise ValueError(f"compressed vocabulary must be >= {min_vocab}")
        object.__setattr__(self, "target_vocab_size", target_vocab_size)
        object.__setattr__(self, "special_source_ids", source_special)
        reserved_start = target_vocab_size - len(source_special)
        object.__setattr__(self, "regular_slots", reserved_start)
        s2c = {sid: reserved_start + i for i, sid in enumerate(source_special)}
        c2s = {cid: sid for sid, cid in s2c.items()}
        object.__setattr__(self, "special_to_compact", s2c)
        object.__setattr__(self, "compact_to_special", c2s)
        object.__setattr__(self, "collision_analysis_summary", None)

    def __len__(self):
        return self.target_vocab_size

    def __getattr__(self, name):
        return getattr(self.base, name)

    def __setattr__(self, name, value):
        if name in {"base", "target_vocab_size", "special_source_ids", "regular_slots",
                    "special_to_compact", "compact_to_special", "collision_analysis_summary"}:
            object.__setattr__(self, name, value)
        else:
            setattr(self.base, name, value)

    def _compress_id(self, token_id):
        token_id = int(token_id)
        return self.special_to_compact.get(token_id, token_id % self.regular_slots)

    def _expand_id(self, token_id):
        token_id = int(token_id)
        return self.compact_to_special.get(token_id, token_id)

    def _map_ids(self, ids, compress=True):
        fn = self._compress_id if compress else self._expand_id
        if torch.is_tensor(ids):
            flat = ids.detach().cpu().reshape(-1).tolist()
            mapped = torch.tensor([fn(x) for x in flat], dtype=ids.dtype, device=ids.device)
            return mapped.reshape(ids.shape)
        if isinstance(ids, tuple):
            return tuple(self._map_ids(x, compress=compress) if isinstance(x, (list, tuple)) else fn(x) for x in ids)
        if isinstance(ids, list):
            if ids and isinstance(ids[0], (list, tuple)):
                return [self._map_ids(x, compress=compress) for x in ids]
            return [fn(x) for x in ids]
        return fn(ids)

    @property
    def eos_token_id(self):
        return self._compress_id(self.base.eos_token_id)

    @property
    def pad_token_id(self):
        src = self.base.pad_token_id if self.base.pad_token_id is not None else self.base.eos_token_id
        return self._compress_id(src)

    @property
    def bos_token_id(self):
        src = self.base.bos_token_id if self.base.bos_token_id is not None else self.base.eos_token_id
        return self._compress_id(src)

    @property
    def all_special_ids(self):
        return [self._compress_id(x) for x in self.base.all_special_ids]

    def encode(self, *args, **kwargs):
        return self._map_ids(self.base.encode(*args, **kwargs), compress=True)

    def decode(self, token_ids, *args, **kwargs):
        return self.base.decode(self._map_ids(token_ids, compress=False), *args, **kwargs)

    def batch_decode(self, sequences, *args, **kwargs):
        expanded = [self._map_ids(seq, compress=False) for seq in sequences]
        return self.base.batch_decode(expanded, *args, **kwargs)

    def __call__(self, *args, **kwargs):
        encoded = self.base(*args, **kwargs)
        if "input_ids" in encoded:
            encoded["input_ids"] = self._map_ids(encoded["input_ids"], compress=True)
        return encoded

    def analyze_collision_projection(self, corpus, report_directory=None):
        """Measure modulo-fold collisions against the actual uncompressed corpus.

        GPT-2 vocabulary entries are byte-pair tokens, not necessarily single
        characters.  Therefore a "character position" here is deliberately a
        PROJECTED uncompressed text offset: each original source token is
        decoded independently, its decoded length is accumulated, and the
        resulting [start,end) span records where that token-piece would have
        occupied the uncompressed stream.

        This follows the collision-accounting convention that is appropriate
        for this script's deterministic modulo-fold compressor: a source ID is
        counted as overlapped when compress->expand does not return that same
        source ID.  In other words, the compact bucket's current representative
        is another source ID.  Special tokens are losslessly reserved and are
        therefore excluded from ordinary collision counts.

        Full overlapping occurrences are streamed to JSONL rather than held in
        RAM.  The metadata JSON keeps aggregate counts plus a small preview.
        Future compression algorithms should supply their own equivalent
        projection rule instead of reusing modulo-specific assumptions.
        """
        report_path = None
        report_fh = None
        if report_directory:
            os.makedirs(report_directory, exist_ok=True)
            report_path = os.path.join(report_directory, "aitech_token_collision_positions.jsonl")
            report_fh = open(report_path, "w", encoding="utf-8")

        # Vocabulary-level accounting: n-k style collision excess for this
        # actual mapping, plus pair occupancy, are useful independent of corpus
        # frequency and correspond to standard hash-bucket collision measures.
        bucket_occupancy = {}
        vocab_overlapped_source_ids = 0
        source_vocab_size = len(self.base)
        for source_id in range(source_vocab_size):
            compact_id = self._compress_id(source_id)
            bucket_occupancy[compact_id] = bucket_occupancy.get(compact_id, 0) + 1
            if self._expand_id(compact_id) != source_id:
                vocab_overlapped_source_ids += 1
        occupied_buckets = len(bucket_occupancy)
        vocab_collision_excess = sum(max(0, n - 1) for n in bucket_occupancy.values())
        vocab_collision_pairs = sum((n * (n - 1)) // 2 for n in bucket_occupancy.values())
        max_bucket_occupancy = max(bucket_occupancy.values(), default=0)

        total_source_tokens = 0
        total_projected_characters = 0
        overlapped_token_occurrences = 0
        overlapped_projected_characters = 0
        overlap_by_compact_id = {}
        preview = []
        corpus_char_cursor = 0

        try:
            for record_index, text in enumerate(corpus):
                source_ids = self.base.encode(str(text), add_special_tokens=False)
                record_char_cursor = 0
                for token_index, source_id in enumerate(source_ids):
                    source_id = int(source_id)
                    compact_id = self._compress_id(source_id)
                    representative_id = self._expand_id(compact_id)
                    try:
                        piece = self.base.decode([source_id], clean_up_tokenization_spaces=False)
                    except TypeError:
                        piece = self.base.decode([source_id])
                    piece_len = len(piece)
                    record_start = record_char_cursor
                    record_end = record_start + piece_len
                    corpus_start = corpus_char_cursor
                    corpus_end = corpus_start + piece_len
                    record_char_cursor = record_end
                    corpus_char_cursor = corpus_end
                    total_source_tokens += 1
                    total_projected_characters += piece_len

                    if representative_id == source_id:
                        continue

                    overlapped_token_occurrences += 1
                    overlapped_projected_characters += piece_len
                    b = overlap_by_compact_id.setdefault(str(compact_id), {
                        "occurrences": 0,
                        "projected_characters": 0,
                        "source_ids": set(),
                        "representative_source_id": int(representative_id),
                    })
                    b["occurrences"] += 1
                    b["projected_characters"] += piece_len
                    b["source_ids"].add(source_id)

                    event = {
                        "record_index": record_index,
                        "token_index": token_index,
                        "source_token_id": source_id,
                        "compact_id": compact_id,
                        "representative_source_id": int(representative_id),
                        "projected_record_char_start": record_start,
                        "projected_record_char_end": record_end,
                        "projected_corpus_char_start": corpus_start,
                        "projected_corpus_char_end": corpus_end,
                        "decoded_piece": piece,
                    }
                    if report_fh is not None:
                        report_fh.write(json.dumps(event, ensure_ascii=False) + "\n")
                    if len(preview) < 32:
                        preview.append(event)

                # Preserve a one-character conceptual separator between records
                # in corpus-global projected offsets. It is not a model token.
                corpus_char_cursor += 1
        finally:
            if report_fh is not None:
                report_fh.close()

        top_buckets = []
        for compact_id, data in sorted(
                overlap_by_compact_id.items(),
                key=lambda kv: (kv[1]["projected_characters"], kv[1]["occurrences"]),
                reverse=True)[:64]:
            top_buckets.append({
                "compact_id": int(compact_id),
                "representative_source_id": data["representative_source_id"],
                "occurrences": data["occurrences"],
                "projected_characters": data["projected_characters"],
                "distinct_overlapped_source_ids": len(data["source_ids"]),
                "sample_source_ids": sorted(data["source_ids"])[:16],
            })

        summary = {
            "projection_version": 1,
            "projection_method": "cumulative-independent-token-decode-character-offsets",
            "collision_rule": "source_id != expand(compress(source_id))",
            "source_vocab_size": source_vocab_size,
            "target_vocab_size": self.target_vocab_size,
            "regular_compact_slots": self.regular_slots,
            "occupied_compact_buckets": occupied_buckets,
            "vocabulary_overlapped_source_ids": vocab_overlapped_source_ids,
            "vocabulary_collision_excess_n_minus_k": vocab_collision_excess,
            "vocabulary_collision_pairs": vocab_collision_pairs,
            "max_bucket_occupancy": max_bucket_occupancy,
            "corpus_source_token_occurrences": total_source_tokens,
            "corpus_projected_characters": total_projected_characters,
            "overlapped_token_occurrences": overlapped_token_occurrences,
            "overlapped_projected_characters": overlapped_projected_characters,
            "overlapped_token_percent": (100.0 * overlapped_token_occurrences / total_source_tokens) if total_source_tokens else 0.0,
            "overlapped_projected_character_percent": (100.0 * overlapped_projected_characters / total_projected_characters) if total_projected_characters else 0.0,
            "positions_file": os.path.basename(report_path) if report_path else None,
            "position_preview": preview,
            "highest_overlap_buckets": top_buckets,
        }
        object.__setattr__(self, "collision_analysis_summary", summary)
        return summary

    def save_pretrained(self, save_directory, *args, **kwargs):
        result = self.base.save_pretrained(save_directory, *args, **kwargs)
        meta = {
            "format": 1,
            "algorithm": "reserved-special-modulo-fold",
            "lossy": True,
            "source_vocab_size": len(self.base),
            "target_vocab_size": self.target_vocab_size,
            "special_source_ids": self.special_source_ids,
            "collision_analysis": self.collision_analysis_summary,
        }
        with open(os.path.join(save_directory, self.METADATA_NAME), "w", encoding="utf-8") as f:
            json.dump(meta, f, indent=2, sort_keys=True)
        return result

    @classmethod
    def load_if_present(cls, base_tokenizer, model_directory):
        path = os.path.join(model_directory, cls.METADATA_NAME)
        if not os.path.isfile(path):
            return base_tokenizer
        with open(path, "r", encoding="utf-8") as f:
            meta = json.load(f)
        print(f"[Tokenizer] Loading persistent lossy ID compression: {len(base_tokenizer):,} -> {int(meta['target_vocab_size']):,} IDs")
        return cls(base_tokenizer, int(meta["target_vocab_size"]), meta.get("special_source_ids"))



def publish_ai_state(key, value):
    """Publish runtime state to GoddessMatrix when embedded; stdout marker is control-plane only."""
    if not os.environ.get("GODDESS_MATRIX_EMBEDDED_TERMINAL"):
        return
    try:
        print(f"[STATE:AI:{str(key).upper()}:{str(value).upper()}]", flush=True)
    except Exception:
        pass

def publish_ai_behavior(mode, wake=False):
    m = str(mode or "normal").strip().lower()
    if m in ("wake: qwen", "wake:qwen"):
        behavior = "WAKE_QWEN"
    elif m == "be":
        behavior = "BE"
    elif m == "ce":
        behavior = "CE"
    elif m == "auto":
        behavior = "AUTO"
    elif wake:
        behavior = "WAKE"
    else:
        behavior = "NORMAL"
    publish_ai_state("BEHAVIOR", behavior)

def run_training_mode():
    publish_ai_state("STAGE", "TRAINING")
    publish_ai_state("ACTIVITY", "PROCESSING")
    """
    Multimodal Llama 4M/15M training across all 7 data directories.
    Native PyTorch primary path; optional Accelerate fallback (exit 42).
    """
    print("\n" + "="*55)
    print("  GODDESS MATRIX \u2014 LLAMA BASE MODEL TRAINING")
    print("="*55)
    print("  4m  : ~4M preset  | 128-hidden | faster iteration")
    print("  15m : ~15M preset | 256-hidden | deeper training")
    print("  c N : fit a specific parameter target, e.g. c 500k, c 12.5m")
    print("  ~   : profile post-decay training data and choose a workload-sized model")
    print("="*55)
    size_choice = input("Model size [4m/15m/c <number>/~, default=4m]: ").strip().lower() or "4m"

    # CUSTOM MODEL SIZE POLICY:
    # The historical 4m/15m presets are intentionally preserved exactly.  A
    # custom `c <number>` request instead searches valid Llama dimensions for
    # an architecture whose estimated parameter count is near the requested
    # target.  The exact instantiated count is printed after model creation.
    # This keeps custom sizing independent from preset compatibility behavior.
    def _parse_custom_target(choice):
        m = re.match(r"^c\s*([0-9]+(?:\.[0-9]+)?)\s*([kmb]?)$", choice)
        if not m:
            return None
        value = float(m.group(1)); suffix = m.group(2)
        multiplier = {"": 1_000_000, "k": 1_000, "m": 1_000_000, "b": 1_000_000_000}[suffix]
        return max(100_000, int(value * multiplier))

    def _custom_llama_dims(target_params, vocab_size=50257):
        """Fit the current Llama architecture as closely as safely possible.

        A numeric `c` request is a parameter target rather than an approximate
        preset.  The fitter uses every parameter-count lever currently safe for
        the generated runtime: hidden width, SwiGLU/MLP width, layer count,
        attention-head layout, grouped-query KV heads, and tied/untied output
        embeddings.  The GPT-2 tokenizer vocabulary is not truncated because
        doing that without a persistent token-ID remapper would make saved
        models unsafe for later inference.  That vocabulary therefore creates
        a real lower bound for very small requested models.
        """
        target_params = max(1, int(target_params))
        if target_params < 5_000_000:
            hidden_max = 256
        elif target_params < 100_000_000:
            hidden_max = 1024
        elif target_params < 1_000_000_000:
            hidden_max = 2048
        else:
            hidden_max = 4096
        best = None
        head_options = (1, 2, 4, 8, 16, 32, 64)
        for hidden in range(4, hidden_max + 1, 4):
            valid_heads = [h for h in head_options if h <= hidden and hidden % h == 0]
            for heads in valid_heads:
                kv_options = [k for k in valid_heads if k <= heads and heads % k == 0]
                for kv_heads in kv_options:
                    kv_dim = hidden * kv_heads // heads
                    for tied in (True, False):
                        embedding_params = vocab_size * hidden * (1 if tied else 2)
                        for layers in range(1, 65):
                            base = embedding_params + hidden
                            per_without_mlp = ((2 * hidden * hidden) +
                                               (2 * hidden * kv_dim) +
                                               (2 * hidden))
                            remaining = target_params - base - layers * per_without_mlp
                            ideal_i = remaining / max(1, (3 * hidden * layers))
                            # Keep the MLP dimension in a useful transformer range.
                            # Without this guard an exact arithmetic fit could choose
                            # hidden=4 plus an enormous MLP, matching the number while
                            # producing a badly unbalanced language model.
                            min_i = max(8, hidden)
                            max_i = max(min_i, hidden * 8)
                            center = int(round(ideal_i / 4.0)) * 4
                            center = min(max_i, max(min_i, center))
                            candidates_i = {center}
                            for ratio in (1.0, 1.5, 2.0, 2.5, 3.0, 4.0, 6.0, 8.0):
                                candidates_i.add(min(max_i, max(min_i, int(round((hidden * ratio) / 4.0)) * 4)))
                            for delta in range(-32, 33, 4):
                                candidates_i.add(min(max_i, max(min_i, center + delta)))
                            for intermediate in candidates_i:
                                estimate = base + layers * (per_without_mlp + 3 * hidden * intermediate)
                                error = abs(estimate - target_params)
                                # Parameter error is always primary. For equally
                                # close fits prefer balanced MLP ratios and modest
                                # depth rather than pathological exact-size shapes.
                                shape_penalty = abs(intermediate - (2 * hidden))
                                depth_penalty = abs(layers - 6)
                                candidate = (error, shape_penalty, depth_penalty,
                                             estimate > target_params, estimate,
                                             hidden, layers, intermediate, heads,
                                             kv_heads, tied)
                                if best is None or candidate < best:
                                    best = candidate
        _, _, _, _, estimate, hidden, layers, intermediate, heads, kv_heads, tied = best
        return hidden, intermediate, layers, heads, kv_heads, tied, estimate

    def _compressed_vocab_fit(target_params, full_vocab_size):
        """Search vocabulary compression as another parameter-fitting lever.

        Only explicit targets use this path. It samples a broad range of compact
        vocabulary sizes, then lets the normal architecture fitter optimize all
        remaining dimensions. The returned vocabulary is deliberately never
        applied without the user's confirmation dialog below.
        """
        full_vocab_size = int(full_vocab_size)
        candidates = {128, 192, 256, 384, 512, 768, 1024, 1536, 2048, 3072,
                      4096, 6144, 8192, 12288, 16384, 24576, 32768, full_vocab_size}
        # Add target-derived neighborhoods so unusual k targets are not forced
        # onto powers of two. Values represent plausible embedding budgets at
        # several small hidden widths.
        for hidden in (4, 8, 12, 16, 24, 32, 48, 64):
            for frac in (0.20, 0.35, 0.50, 0.65, 0.80):
                v = int((target_params * frac) / max(1, hidden))
                for delta in (-256, -128, -64, 0, 64, 128, 256):
                    candidates.add(v + delta)
        candidates = sorted(v for v in candidates if 128 <= v <= full_vocab_size)
        best = None
        for vocab in candidates:
            dims = _custom_llama_dims(target_params, vocab)
            estimate = dims[-1]
            candidate = (abs(estimate - target_params), abs(vocab - min(full_vocab_size, 8192)), vocab, dims)
            if best is None or candidate < best:
                best = candidate
        _, _, vocab, dims = best
        return vocab, dims

    def _profile_corpus_for_size(corpus, tokenizer_obj):
        """Profile the actual post-decay workload for `~` auto sizing.

        This happens after text decay and image-to-record expansion, so the
        sizing decision reflects what will really be tokenized and trained.
        The current reproducible heuristic aims near 20 effective training
        tokens per parameter and includes planned epoch exposure.  It is a
        workload-sizing policy, not a claim of a universal optimum, and is kept
        isolated so future research can revise it without changing presets or
        explicit `c` target-fitting behavior.
        """
        total_tokens = 0
        unique_ids = set()
        batch_size = 128
        for start in range(0, len(corpus), batch_size):
            batch = corpus[start:start + batch_size]
            enc = tokenizer_obj(
                batch, add_special_tokens=False,
                truncation=False, padding=False, verbose=False
            )["input_ids"]
            for ids in enc:
                total_tokens += len(ids)
                unique_ids.update(ids)
        total_tokens = max(1, total_tokens)
        epochs_for_sizing = 5
        target = max(100_000, int((total_tokens * epochs_for_sizing) / 20.0))
        if target > 8_000_000:
            epochs_for_sizing = 20
            target = max(100_000, int((total_tokens * epochs_for_sizing) / 20.0))
        return target, total_tokens, len(unique_ids), epochs_for_sizing

    custom_target = _parse_custom_target(size_choice)
    adaptive_size = (size_choice == "~")
    allow_token_compression = False
    compressed_vocab_target = None
    if custom_target is not None:
        # First test the safe/full-tokenizer architecture. If the requested
        # target cannot be approached closely, offer a lossy compression lane.
        # This is opt-in because folded IDs can collide and decoding becomes an
        # approximation. "No" intentionally returns to this same size menu.
        _full_vocab_preview = 50257 + len(SPECIAL_TOKENS)
        _safe_dims = _custom_llama_dims(custom_target, _full_vocab_preview)
        _safe_error = abs(_safe_dims[-1] - custom_target)
        _compression_vocab, _compression_dims = _compressed_vocab_fit(custom_target, _full_vocab_preview)
        _compression_error = abs(_compression_dims[-1] - custom_target)
        if _compression_vocab < _full_vocab_preview and _compression_error < _safe_error:
            print("\n" + "!"*66)
            print("  WARNING — LOSSY TOKEN-ID COMPRESSION REQUIRED FOR CLOSER FIT")
            print("!"*66)
            print(f"  Requested target       : {custom_target:,} parameters")
            print(f"  Full tokenizer fit     : {_safe_dims[-1]:,} ({_safe_dims[-1]-custom_target:+,})")
            print(f"  Compressed-vocab fit   : {_compression_dims[-1]:,} ({_compression_dims[-1]-custom_target:+,})")
            print(f"  Token ID space         : ~{_full_vocab_preview:,} -> {_compression_vocab:,}")
            print("  Out-of-range source IDs will be algorithmically folded into")
            print("  the reduced ID space. Multiple source tokens can therefore share")
            print("  one model ID; reverse decoding uses a representative token and is lossy.")
            print("  A persistent compression map/algorithm descriptor will be saved with")
            print("  the checkpoint and automatically reloaded for chat/inference.")
            print("  If accepted, AItech will also measure actual corpus collisions and")
            print("  projected uncompressed character spans, saving a JSONL position report.")
            print("!"*66)
            confirm = input("Use lossy algorithmic token-ID compression? [y/N]: ").strip().lower()
            if confirm not in ("y", "yes"):
                print("[i] Compression declined. Returning to the model-size menu.\n")
                return run_training_mode()
            allow_token_compression = True
            compressed_vocab_target = _compression_vocab
            print(f"[i] Compression accepted. Target compact vocabulary: {compressed_vocab_target:,} IDs")

    if custom_target is not None:
        _preview_vocab = compressed_vocab_target if allow_token_compression else 50257
        (MODEL_HIDDEN, MODEL_INTERMEDIATE, MODEL_LAYERS, MODEL_HEADS,
         MODEL_KV_HEADS, MODEL_TIE_EMBEDDINGS, estimated_params) = _custom_llama_dims(custom_target, _preview_vocab)
        target_m = custom_target / 1_000_000
        MODEL_SIZE_LABEL = f"CUSTOM {target_m:g}M"
        custom_slug = (f"{target_m:g}").replace(".", "p")
        out_dir = os.path.join(MODELS_DIR, f"hf_custom_{custom_slug}m_model")
        MAX_LENGTH = TRAINING_BATCH_SEQUENCE_CFG if custom_target <= 8_000_000 else (1536 if custom_target <= 40_000_000 else 2048)
        EPOCHS = 5 if custom_target <= 8_000_000 else 20
        BATCH_SIZE = 4 if custom_target <= 8_000_000 else (2 if custom_target <= 40_000_000 else 1)
        LR = 5e-4 if custom_target <= 8_000_000 else 1e-4
        DEFAULT_MODE = "10%w" if custom_target <= 8_000_000 else "allw"
        diff = estimated_params - custom_target
        pct = abs(diff) / custom_target * 100.0
        print(f"  Custom target: {custom_target:,} parameters")
        print(f"  Fitted config: {estimated_params:,} params ({diff:+,}, {pct:.4f}% error)")
        print(f"  hidden={MODEL_HIDDEN} | mlp={MODEL_INTERMEDIATE} | layers={MODEL_LAYERS} | heads={MODEL_HEADS} | kv={MODEL_KV_HEADS} | tied={MODEL_TIE_EMBEDDINGS}")
    elif adaptive_size:
        # Final dimensions are deliberately deferred until corpus creation.
        MODEL_HIDDEN=128; MODEL_INTERMEDIATE=256; MODEL_LAYERS=4; MODEL_HEADS=4
        MODEL_KV_HEADS=4; MODEL_TIE_EMBEDDINGS=False
        MAX_LENGTH=TRAINING_BATCH_SEQUENCE_CFG; EPOCHS=5; BATCH_SIZE=4; LR=5e-4
        out_dir=os.path.join(MODELS_DIR, "hf_auto_model")
        DEFAULT_MODE="10%w"; MODEL_SIZE_LABEL="AUTO (~ pending corpus profile)"
    elif size_choice == "15m":
        MODEL_HIDDEN=256; MODEL_INTERMEDIATE=512; MODEL_LAYERS=6; MODEL_HEADS=8
        MODEL_KV_HEADS=8; MODEL_TIE_EMBEDDINGS=False
        MAX_LENGTH=1536; EPOCHS=20; BATCH_SIZE=2; LR=1e-4
        out_dir=os.path.join(MODELS_DIR, "hf_base_model")
        DEFAULT_MODE="allw"; MODEL_SIZE_LABEL="15M"
    else:
        if size_choice not in ("4m", "4"):
            print(f"[!] Unrecognized model size '{size_choice}'. Using 4m preset.")
        MODEL_HIDDEN=128; MODEL_INTERMEDIATE=256; MODEL_LAYERS=4; MODEL_HEADS=4
        MODEL_KV_HEADS=4; MODEL_TIE_EMBEDDINGS=False
        MAX_LENGTH=TRAINING_BATCH_SEQUENCE_CFG; EPOCHS=5; BATCH_SIZE=4; LR=5e-4
        out_dir=os.path.join(MODELS_DIR, "hf_4m_model")
        DEFAULT_MODE="10%w"; MODEL_SIZE_LABEL="4M"

    # A B-created blank model owns its requested checkpoint path. Size presets,
    # `c`, and `~` describe architecture, not identity, so they must not rename
    # a user-named model behind the selector's back.
    if MODEL_SEED_ID is not None:
        out_dir = MODEL_PATH
        print(f"  Named model output: {out_dir}")

    MODEL_CONTEXT_TOKENS = TRAINING_MODEL_CONTEXT_CFG
    write_text_view("training", "LLAMA BASE CONFIG",
        f"Size: {MODEL_SIZE_LABEL}",
        f"Output: {out_dir}", f"Max length: {MAX_LENGTH}",
        f"Epochs: {EPOCHS}", f"LR: {LR}")
    write_progress(2, "CONFIGURING")

    print("\n" + "="*55 + "\n  CONFIGURE DATA DECAY INGESTION\n" + "="*55)
    print("  s / allc / allw / [N]c / [N]%c / [N]w / [N]%w\n" + "="*55)
    user_mode  = input(f"Decay mode [default: {DEFAULT_MODE}]: ").strip().lower() or DEFAULT_MODE
    decay_unit = "single"; decay_value = 1; is_percentage = False
    m = re.match(r"^(\d+)(%?)(c|w)$", user_mode)
    if user_mode == "allc":   decay_unit,decay_value,is_percentage = "char",1,False
    elif user_mode == "allw": decay_unit,decay_value,is_percentage = "word",1,False
    elif user_mode in ["s","single"]: decay_unit = "single"
    elif m:
        v,pct,u   = m.groups(); decay_value=int(v)
        is_percentage=(pct=="%"); decay_unit="char" if u=="c" else "word"
    else: print("[!] Invalid. Defaulting to single scan.")

    corpus = semantic_memory_training_records()
    try:
        ref_index = _reference_index_path()
        if os.path.exists(ref_index):
            os.remove(ref_index)
    except OSError:
        pass
    seen = set()
    territory_files = 0
    territory_folders = 0
    opaque_files = 0
    # AutoKernel(70)-AbacusAI: roadmap items 2-6. Read the ChatHistory Learning
    # Configuration, classify every discovered file into a SourceRecord BEFORE
    # exposing it (item 3), apply ROOT/EXPERIENCE/REFERENCE weights and
    # namespaces (items 4/5), and record OBSERVED relationships (item 6).
    learning_cfg = load_learning_configuration()
    learning_fp = learning_configuration_fingerprint(learning_cfg)
    print(f"  Learning Configuration: {learning_cfg.get('_path') or 'not found (defaults)'} | fingerprint {learning_fp}")
    source_registry = _load_source_registry()
    relation_store = _load_relations()
    layer_counts = {"ROOT": 0, "EXPERIENCE": 0, "REFERENCE": 0, "WITHHELD": 0}
    root_records = []
    # AutoKernel(71)-AbacusAI: self-knowledge first (Darek: "so that it can know
    # itself first").  AutoKernel.sh goes to the FRONT of the corpus as ROOT and
    # joins root_records, so ROOT validation and mix-back protect it too.
    self_records, self_source = self_knowledge_records(learning_cfg, source_registry, relation_store)
    if self_records:
        corpus[0:0] = self_records
        root_records.extend(self_records)
        layer_counts["ROOT"] += 1
        seen.add(os.path.realpath(self_source["path"]))   # never trained twice
    # AutoKernel(71)-AbacusAI: growing derived maps for books and included txt.
    interactions = interaction_text()
    map_counts = {"documents": 0, "records": 0, "max_depth": 0, "skipped_nested": 0}
    for kind, fpath, relpath in iter_training_territory():
        real = os.path.realpath(fpath)
        if real in seen:
            continue
        seen.add(real)
        if kind == "folder":
            territory_folders += 1
            corpus.append(generate_folder_boundary_record(fpath, relpath))
            continue

        territory_files += 1
        ext = Path(fpath).suffix.lower()
        label = "session.noq/" + relpath
        source_policy = classify_training_source(fpath, relpath)
        admission = training_admission(fpath, relpath, source_policy, learning_cfg)
        if admission[0] == "SKIPPED":          # AutoKernel(71)-AbacusAI: mode.nested=Off
            map_counts["skipped_nested"] += 1
            continue
        prior = source_registry.setdefault("records", {})
        source_record = make_source_record(fpath, relpath, source_policy, admission)
        prior.setdefault(source_record["source_id"], {"source_id": source_record["source_id"],
                                                      "last_path": real})["source_record"] = source_record
        record_relationship(source_record["title"], "IS_SOURCE_TYPE", source_record["source_type"],
                            source_record["namespace"], "OBSERVED", [source_record["source_id"]],
                            "classified during training intake", data=relation_store)
        if source_policy.get("mode") == "REFERENCE_ONLY":
            opaque_files += 1
            index_reference_only_source(fpath, relpath, source_policy)
            corpus.append(generate_reference_only_record(fpath, relpath, source_policy))
            continue
        # AutoKernel(71)-AbacusAI: derived maps are built for withheld books
        # (mode.book=Derived maps) AND for admitted txt/md documents, and grow
        # one level deeper each Train/ReTrain.  Layer weights still apply.
        if wants_book_maps(fpath, source_record, learning_cfg):
            map_recs, map_depth = book_map_records(fpath, source_record, learning_cfg,
                                                   relation_store, interactions)
            if map_recs:
                corpus.extend(namespaced_records(map_recs, source_record, learning_cfg))
                map_counts["documents"] += 1
                map_counts["records"] += len(map_recs)
                map_counts["max_depth"] = max(map_counts["max_depth"], map_depth)
        if admission[0] != "CONTENT":
            opaque_files += 1
            layer_counts["WITHHELD"] += 1
            corpus.append(generate_withheld_record(relpath, source_record))
            continue
        layer_counts[source_record["layer"]] += 1
        if ext in _IMAGE_TRAINING_EXTENSIONS:
            image_records = generate_pixel_decay_records(
                fpath, label, decay_unit, decay_value, is_percentage
            )
            if image_records:
                corpus.extend(namespaced_records(image_records, source_record, learning_cfg))
            else:
                opaque_files += 1
                corpus.append(generate_opaque_file_record(fpath, relpath))
        elif ext in _TEXTLIKE_TRAINING_EXTENSIONS or not ext:
            text_records = generate_text_decay_records(
                fpath, label, decay_unit, decay_value, is_percentage
            )
            if text_records:
                scoped = namespaced_records(text_records, source_record, learning_cfg)
                corpus.extend(scoped)
                if source_record["layer"] == "ROOT":
                    root_records.extend(scoped)
            else:
                opaque_files += 1
                corpus.append(generate_opaque_file_record(fpath, relpath))
        else:
            opaque_files += 1
            corpus.append(generate_opaque_file_record(fpath, relpath))
    _save_source_registry(source_registry)
    _save_relations(relation_store)
    corpus.extend(relationship_training_records())
    root_mix = root_mix_records(root_records, learning_cfg, MODEL_RANDOM_SEED or 0)
    corpus.extend(root_mix)
    print(
        f"  Training territory: {territory_files} files, "
        f"{territory_folders} folder boundaries, {opaque_files} structural-only files"
    )
    print(
        f"  Learning layers: ROOT={layer_counts['ROOT']} EXPERIENCE={layer_counts['EXPERIENCE']} "
        f"REFERENCE={layer_counts['REFERENCE']} withheld={layer_counts['WITHHELD']} | "
        f"ROOT mix-back records={len(root_mix)}"
    )
    # AutoKernel(71)-AbacusAI: self-knowledge and derived-map summary.
    print(
        f"  Self-knowledge records={len(self_records)} | derived maps: {map_counts['documents']} documents, "
        f"{map_counts['records']} map records, deepest level {map_counts['max_depth']} | "
        f"nested projects skipped={map_counts['skipped_nested']}"
    )
    if not corpus: corpus = ["User: Hello\nAssistant: System ready."]
    print(f"  Total training records: {len(corpus)}")

    tokenizer_t = GPT2Tokenizer.from_pretrained("gpt2")
    tokenizer_t.add_special_tokens({"additional_special_tokens": SPECIAL_TOKENS,
                                     "pad_token": "<|endoftext|>"})
    tokenizer_t.model_max_length = MODEL_CONTEXT_TOKENS

    if custom_target is not None:
        # Refit against the tokenizer's FINAL vocabulary. When the user opted
        # into compression, wrap only after special-token creation so those IDs
        # can be reserved correctly in the compact space.
        if allow_token_compression:
            final_compact_vocab, compact_dims = _compressed_vocab_fit(custom_target, len(tokenizer_t))
            # Do not unexpectedly enlarge beyond the already-confirmed preview.
            final_compact_vocab = min(final_compact_vocab, compressed_vocab_target or final_compact_vocab)
            tokenizer_t = CompressedTokenizerAdapter(tokenizer_t, final_compact_vocab)
            print(f"  Persistent token-ID compression active: source vocab -> {len(tokenizer_t):,} model IDs")
            collision_stats = tokenizer_t.analyze_collision_projection(corpus, out_dir)
            print("  Compression collision projection:")
            print(f"    vocab source IDs overlapped : {collision_stats['vocabulary_overlapped_source_ids']:,}")
            print(f"    bucket collision pairs      : {collision_stats['vocabulary_collision_pairs']:,}")
            print(f"    corpus token overlaps       : {collision_stats['overlapped_token_occurrences']:,} "
                  f"({collision_stats['overlapped_token_percent']:.2f}%)")
            print(f"    projected chars overlapped  : {collision_stats['overlapped_projected_characters']:,} "
                  f"({collision_stats['overlapped_projected_character_percent']:.2f}%)")
            print(f"    projected positions         : {os.path.join(out_dir, 'aitech_token_collision_positions.jsonl')}")
        (MODEL_HIDDEN, MODEL_INTERMEDIATE, MODEL_LAYERS, MODEL_HEADS,
         MODEL_KV_HEADS, MODEL_TIE_EMBEDDINGS, estimated_params) = _custom_llama_dims(custom_target, len(tokenizer_t))
        diff = estimated_params - custom_target
        pct = abs(diff) / custom_target * 100.0
        print(f"  Final tokenizer-aware fit: {estimated_params:,} params ({diff:+,}, {pct:.4f}% error) | model vocab={len(tokenizer_t):,}")


    if adaptive_size:
        auto_target, workload_tokens, unique_token_ids, suggested_epochs = _profile_corpus_for_size(corpus, tokenizer_t)
        (MODEL_HIDDEN, MODEL_INTERMEDIATE, MODEL_LAYERS, MODEL_HEADS,
         MODEL_KV_HEADS, MODEL_TIE_EMBEDDINGS, estimated_params) = _custom_llama_dims(auto_target, len(tokenizer_t))
        EPOCHS = suggested_epochs
        MAX_LENGTH = 512 if auto_target <= 8_000_000 else (1536 if auto_target <= 40_000_000 else 2048)
        BATCH_SIZE = 4 if auto_target <= 8_000_000 else (2 if auto_target <= 40_000_000 else 1)
        LR = 5e-4 if auto_target <= 8_000_000 else 1e-4
        MODEL_SIZE_LABEL = f"AUTO ~ {auto_target/1_000_000:g}M target"
        if MODEL_SEED_ID is None:
            out_dir = os.path.join(MODELS_DIR, f"hf_auto_{auto_target}_model")
        diff = estimated_params - auto_target
        pct = abs(diff) / auto_target * 100.0
        print("\n  [~] Workload sizing complete")
        print(f"  Post-decay records: {len(corpus):,}")
        print(f"  Post-decay tokens : {workload_tokens:,} | unique token IDs: {unique_token_ids:,}")
        print(f"  Derived target    : {auto_target:,} parameters ({suggested_epochs} planned epochs / ~20 effective tokens per parameter)")
        print(f"  Fitted config     : {estimated_params:,} params ({diff:+,}, {pct:.4f}% error)")
        print(f"  hidden={MODEL_HIDDEN} | mlp={MODEL_INTERMEDIATE} | layers={MODEL_LAYERS} | heads={MODEL_HEADS} | kv={MODEL_KV_HEADS} | tied={MODEL_TIE_EMBEDDINGS}")


    decay_mode_label = (
        "allc" if decay_unit == "char" and decay_value == 1 and not is_percentage else
        "allw" if decay_unit == "word" and decay_value == 1 and not is_percentage else
        (f"{decay_value}{'%' if is_percentage else ''}{'c' if decay_unit == 'char' else 'w'}"
         if decay_unit in ("char", "word") else "single")
    )
    corpus, training_continuity_session = prepare_hierarchical_training_corpus(
        corpus, tokenizer_t, "LLAMA",
        logical_window_tokens=MODEL_CONTEXT_TOKENS,
        batch_window_tokens=MAX_LENGTH,
        decay_mode=decay_mode_label,
    )
    print(
        f"  [Continuity] prepared={len(corpus):,} | "
        f"oversized={training_continuity_session.get('oversized_records_translated',0)} | "
        f"parents={training_continuity_session.get('logical_parent_count',0)} | "
        f"windows={training_continuity_session.get('neural_window_count',0)}"
    )


    def tokenize_fn(examples):
        tok = tokenizer_t(examples["text"],truncation=True,max_length=MAX_LENGTH,padding="max_length",verbose=False)
        tok["labels"] = [ids.copy() for ids in tok["input_ids"]]
        return tok

    ds = HFDataset.from_dict({"text": corpus}).map(tokenize_fn,batched=True,remove_columns=["text"])
    ds.set_format(type="torch", columns=["input_ids","attention_mask","labels"])
    train_loader = DataLoader(ds, batch_size=BATCH_SIZE, shuffle=True)

    cfg = LlamaConfig(
        vocab_size=len(tokenizer_t), hidden_size=MODEL_HIDDEN,
        intermediate_size=MODEL_INTERMEDIATE, num_hidden_layers=MODEL_LAYERS,
        num_attention_heads=MODEL_HEADS, num_key_value_heads=MODEL_KV_HEADS,
        tie_word_embeddings=MODEL_TIE_EMBEDDINGS, pad_token_id=tokenizer_t.eos_token_id,
        bos_token_id=tokenizer_t.eos_token_id, eos_token_id=tokenizer_t.eos_token_id,
        max_position_embeddings=MODEL_CONTEXT_TOKENS,
    )
    if MODEL_RANDOM_SEED is not None:
        random.seed(MODEL_RANDOM_SEED)
        torch.manual_seed(MODEL_RANDOM_SEED)
        if torch.cuda.is_available():
            torch.cuda.manual_seed_all(MODEL_RANDOM_SEED)
        print(f"  Applying model seed/ID before initialization: {MODEL_SEED_ID} ({MODEL_RANDOM_SEED})")
    model_t = LlamaForCausalLM(cfg)
    actual_params = sum(p.numel() for p in model_t.parameters())
    print(f"  Instantiated parameters: {actual_params:,}")
    write_text_view("training", "MODEL PARAMETER COUNT",
                    f"Requested/config: {MODEL_SIZE_LABEL}",
                    f"Actual parameters: {actual_params:,}")

    def _run_native():
        dev, backend = select_native_device(); print(f"  Backend: {backend}")
        model_t.to(dev); opt = AdamW(model_t.parameters(), lr=LR); model_t.train()
        for epoch in range(EPOCHS):
            total=0.0; cnt=0
            for batch in train_loader:
                ids=batch["input_ids"].to(dev); msk=batch["attention_mask"].to(dev)
                lbls=ids.clone(); lbls[msk==0]=-100
                opt.zero_grad(set_to_none=True)
                loss=model_t(input_ids=ids,attention_mask=msk,labels=lbls).loss
                loss.backward(); opt.step(); total+=loss.item(); cnt+=1
            avg=total/max(1,cnt); pct=int(((epoch+1)/EPOCHS)*95)
            print(f"  Epoch {epoch+1}/{EPOCHS} | Loss: {avg:.4f}")
            write_progress(pct, f"EPOCH {epoch+1}/{EPOCHS}")
            write_art(f"BASE {MODEL_SIZE_LABEL} TRAINING",
                      f"epoch:{epoch+1}/{EPOCHS}", f"loss:{avg:.4f}", backend, f"{pct}%")
        root_ckpt = root_checkpoint(out_dir)  # AutoKernel(70)-AbacusAI: item 4 checkpoint
        os.makedirs(out_dir,exist_ok=True)
        model_t.save_pretrained(out_dir); tokenizer_t.save_pretrained(out_dir)
        _save_model_identity(out_dir)
        # AutoKernel(70)-AbacusAI: item 4 ROOT validation/rollback + item 2 stamp
        root_report = root_validation_guard(out_dir, root_ckpt, root_records, learning_cfg)
        stamp_model_learning_configuration(out_dir, learning_cfg, {"root_validation": root_report.get("result")})
        _verify_chat_discoverable_checkpoint(out_dir)
        finalize_training_continuity_session(
            training_continuity_session, "COMPLETE",
            {"backend": backend, "output_dir": out_dir}
        )
        write_progress(100, f"SAVED \u2014 {out_dir}")
        print(f"\n[\u2713] Llama model saved to '{out_dir}'")

    def _run_accelerate():
        try: from accelerate import Accelerator
        except ImportError: print("[!] Accelerate not installed."); return False
        acc=Accelerator(); opt=AdamW(model_t.parameters(),lr=LR)
        pm,po,pl=acc.prepare(model_t,opt,train_loader); pm.train()
        for epoch in range(EPOCHS):
            total=0.0; cnt=0
            for batch in pl:
                ids=batch["input_ids"]; msk=batch["attention_mask"]
                lbls=ids.clone(); lbls[msk==0]=-100
                po.zero_grad(set_to_none=True)
                loss=pm(input_ids=ids,attention_mask=msk,labels=lbls).loss
                acc.backward(loss); po.step(); total+=loss.detach().float().item(); cnt+=1
            if acc.is_main_process:
                avg=total/max(1,cnt); print(f"  Epoch {epoch+1}/{EPOCHS} | Loss: {avg:.4f}")
        if acc.is_main_process:
            root_ckpt = root_checkpoint(out_dir)  # AutoKernel(70)-AbacusAI: item 4 checkpoint
            os.makedirs(out_dir,exist_ok=True)
            acc.unwrap_model(pm).save_pretrained(out_dir); tokenizer_t.save_pretrained(out_dir)
            _save_model_identity(out_dir)
            # AutoKernel(70)-AbacusAI: item 4 ROOT validation/rollback + item 2 stamp
            root_report = root_validation_guard(out_dir, root_ckpt, root_records, learning_cfg)
            stamp_model_learning_configuration(out_dir, learning_cfg, {"root_validation": root_report.get("result")})
            _verify_chat_discoverable_checkpoint(out_dir)
            finalize_training_continuity_session(
                training_continuity_session, "COMPLETE",
                {"backend": "accelerate", "output_dir": out_dir}
            )
        acc.wait_for_everyone(); return True

    if USE_ACCELERATE_FALLBACK:
        if not _run_accelerate(): sys.exit(1)
    else:
        try: _run_native()
        except (KeyboardInterrupt,SystemExit): raise
        except Exception as exc:
            print(f"\n[!] Native training failed: {type(exc).__name__}: {exc}")
            sys.exit(NATIVE_FALLBACK_EXIT_CODE)




# ── HEADPHONE AUDIO/TEXT TRANSLATION ───────────────────────────────────────
def _run_headphone_stt(command, payload, channel="ear"):
    """Translate received sensory bytes to model-readable UTF-8 text.

    Blank command preserves legacy behavior by decoding the payload directly.
    Configured commands consume bytes on stdin, or a temp file when {input} is
    present, and must return recognized text on stdout.
    """
    raw = bytes(payload or b"")
    cmd = str(command or "").strip()
    if not raw:
        return ""
    if not cmd:
        return raw.decode("utf-8", errors="ignore").strip()
    tmp_path = None
    try:
        run_cmd = cmd
        stdin_data = raw
        if "{input}" in run_cmd:
            fd, tmp_path = tempfile.mkstemp(prefix="aitech_headphone_", suffix=".audio")
            with os.fdopen(fd, "wb") as f:
                f.write(raw)
            run_cmd = run_cmd.replace("{input}", shlex.quote(tmp_path))
            stdin_data = None
        result = subprocess.run(
            run_cmd, input=stdin_data, stdout=subprocess.PIPE,
            stderr=subprocess.PIPE, shell=True, timeout=120,
        )
        text = result.stdout.decode("utf-8", errors="ignore").strip()
        if not text:
            update_gui_chat("SYS", f"{channel} STT command produced no transcript")
        return text
    except Exception as exc:
        update_gui_chat("SYS", f"{channel} STT conversion failed: {exc}")
        return ""
    finally:
        if tmp_path:
            try: os.unlink(tmp_path)
            except OSError: pass


def _run_headphone_tts(command, text, source="mouth"):
    """Send model text through the configured headphone/TTS command."""
    cmd = str(command or "").strip()
    speech = str(text or "").strip()
    if not cmd or not speech:
        return False
    try:
        subprocess.Popen(
            cmd, stdin=subprocess.PIPE, stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL, shell=True,
        ).communicate(speech.encode("utf-8"), timeout=120)
        return True
    except Exception as exc:
        update_gui_chat("SYS", f"{source} TTS conversion failed: {exc}")
        return False


# ── SENSORY HEADSET (Left Ear, Right Ear, Mouth) ─────────────────────────
class MouthHandler(BaseHTTPRequestHandler):
    def do_OPTIONS(self):
        self.send_response(200)
        self.send_header('Access-Control-Allow-Origin', '*')
        self.send_header('Access-Control-Allow-Methods', 'GET, POST, OPTIONS')
        self.send_header('Access-Control-Allow-Headers', 'Content-Type')
        self.end_headers()

    def do_POST(self):
        global session_history
        if self.path == "/api/v1/generate":
            content_length = int(self.headers['Content-Length'])
            post_data = self.rfile.read(content_length)
            req = json.loads(post_data.decode('utf-8'))
            prompt = req.get("prompt", "").strip()

            sys.stdout.write(f"\r\033[K\n[Nervous System] Headset receiving simulated audio stream:\n\033[1;35m[Left & Right Ears] > {prompt}\033[0m\n")
            sys.stdout.flush()

            inputs = tokenizer(f"User: {prompt}\nAssistant:", return_tensors="pt").to(device)
            model.eval()
            with torch.no_grad():
                out = model.generate(
                    **inputs, max_new_tokens=150, 
                    pad_token_id=tokenizer.eos_token_id, 
                    do_sample=True, temperature=0.75
                )
            response = tokenizer.decode(out[0][inputs['input_ids'].shape[1]:], skip_special_tokens=True).strip()

            display_response = colorize_cognition(response)
            sys.stdout.write(terminal_sensory(f"Mouth (HTTP:{self.server.server_port}): {display_response}") + "\n\n")
            sys.stdout.flush()

            interaction_log = f"\n[{time.strftime('%Y-%m-%dT%H:%M:%S')}] User (Headset): {prompt}\nAssistant: {response}\n"
            session_history += interaction_log
            mark_wake_consolidation_if_needed()
            append_memory_file(CHAT_LOG, interaction_log, what="headset interaction", why="journal.txt owns simulated interactions") 

            update_gui_chat("EARS", prompt)
            update_gui_chat("MOUTH", response)
            publish_headset_output(response, source="Sensory HTTP")
            publish_vision_output(response, source="Sensory HTTP")
            _run_headphone_tts(HEADPHONE_TTS_MIC_CMD_CFG, response, source="Sensory Mouth")

            self.send_response(200)
            self.send_header('Content-type', 'application/json')
            self.send_header('Access-Control-Allow-Origin', '*')
            self.end_headers()
            res_data = json.dumps({"results": [{"text": response}]})
            self.wfile.write(res_data.encode('utf-8'))
        else:
            self.send_response(404)
            self.end_headers()

    def log_message(self, format, *args):
        pass 

class MouthEngine(threading.Thread):
    def __init__(self, host="127.0.0.1", port=6776):
        super().__init__(daemon=True)
        self.host = host
        self.port = port
    def run(self):
        try:
            server = HTTPServer((self.host, self.port), MouthHandler)
            server.serve_forever()
        except Exception: pass

class LeftEarEngine(threading.Thread):
    def __init__(self, host="127.0.0.1", port=6556):
        super().__init__(daemon=True)
        self.host = host
        self.port = port
    def run(self):
        srv = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        srv.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        try:
            srv.bind((self.host, self.port))
            srv.listen(5)
            while True:
                client, _ = srv.accept()
                threading.Thread(target=self.handle, args=(client,), daemon=True).start()
        except Exception: pass
        
    def handle(self, client):
        global session_history
        try:
            raw_data = client.recv(65536)
            data = _run_headphone_stt(HEADPHONE_STT_LEFT_CMD_CFG, raw_data, channel="Left Ear")
            if not data: return
            sys.stdout.write(f"\r\033[K\n" + terminal_sensory(f"[Nervous System] Raw auditory input detected:\n[Left Ear] (TCP:{self.port}) > {data}") + "\n")
            sys.stdout.flush()
            
            inputs = tokenizer(f"User: {data}\nAssistant:", return_tensors="pt").to(device)
            model.eval()
            with torch.no_grad():
                out = model.generate(**inputs, max_new_tokens=150, pad_token_id=tokenizer.eos_token_id, do_sample=True, temperature=0.75)
            response = tokenizer.decode(out[0][inputs['input_ids'].shape[1]:], skip_special_tokens=True).strip()
            
            display_response = colorize_cognition(response)
            sys.stdout.write(terminal_sensory(f"Mouth: {display_response}") + "\n\n")
            sys.stdout.flush()
            
            interaction_log = f"\n[{time.strftime('%Y-%m-%dT%H:%M:%S')}] User (Left Ear): {data}\nAssistant: {response}\n"
            session_history += interaction_log
            mark_wake_consolidation_if_needed()
            update_gui_chat("L-EAR", data)
            update_gui_chat("MOUTH", response)
            publish_headset_output(response, source="Left Ear")
            publish_vision_output(response, source="Left Ear")
            _run_headphone_tts(HEADPHONE_TTS_MIC_CMD_CFG, response, source="Sensory Mouth")
        except Exception: pass
        finally:
            client.close()

class RightEarEngine(threading.Thread):
    def __init__(self, host="127.0.0.1", port=6556):
        super().__init__(daemon=True)
        self.host = host
        self.port = port
    def run(self):
        srv = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        try:
            srv.bind((self.host, self.port))
            while True:
                data, _ = srv.recvfrom(65536)
                decoded = _run_headphone_stt(HEADPHONE_STT_RIGHT_CMD_CFG, data, channel="Right Ear")
                if not decoded: continue
                sys.stdout.write(f"\r\033[K\n" + terminal_sensory(f"[Nervous System] Raw auditory input detected:\n[Right Ear] (UDP:{self.port}) > {decoded}") + "\n")
                sys.stdout.flush()
                
                inputs = tokenizer(f"User: {decoded}\nAssistant:", return_tensors="pt").to(device)
                model.eval()
                with torch.no_grad():
                    out = model.generate(**inputs, max_new_tokens=150, pad_token_id=tokenizer.eos_token_id, do_sample=True, temperature=0.75)
                response = tokenizer.decode(out[0][inputs['input_ids'].shape[1]:], skip_special_tokens=True).strip()
                
                display_response = colorize_cognition(response)
                sys.stdout.write(terminal_sensory(f"Mouth: {display_response}") + "\n\n")
                sys.stdout.flush()
                
                interaction_log = f"\n[{time.strftime('%Y-%m-%dT%H:%M:%S')}] User (Right Ear): {decoded}\nAssistant: {response}\n"
                session_history += interaction_log
                mark_wake_consolidation_if_needed()
                update_gui_chat("R-EAR", decoded)
                update_gui_chat("MOUTH", response)
                publish_headset_output(response, source="Right Ear")
                publish_vision_output(response, source="Right Ear")
                _run_headphone_tts(HEADPHONE_TTS_MIC_CMD_CFG, response, source="Sensory Mouth")
        except Exception: pass


# ── OPTIONAL HEADSET EMULATOR DAEMONS ────────────────────────────────────────
# Historical command naming requested by the project:
#   spkr -u / spkr -d  -> raise/lower BOTH STT/text input listeners (TCP + UDP)
#   mic  -u / mic  -d  -> raise/lower the HTTP model-output/TTS feed
# The names are intentionally preserved even though the transport direction may
# look inverse from conventional microphone/speaker terminology.
HEADSET_OUTPUT_LOCK = threading.Lock()
HEADSET_OUTPUT_STATE = {"sequence": 0, "text": "", "source": "boot", "timestamp": 0.0}
headset_input_daemon = None
headset_output_daemon = None


def publish_headset_output(text, source="model"):
    """Publish plain model text for a speech-synthesis/headset emulator."""
    clean = str(text or "").strip()
    if not clean:
        return
    with HEADSET_OUTPUT_LOCK:
        HEADSET_OUTPUT_STATE["sequence"] += 1
        HEADSET_OUTPUT_STATE["text"] = clean
        HEADSET_OUTPUT_STATE["source"] = str(source)
        HEADSET_OUTPUT_STATE["timestamp"] = time.time()


def _headset_infer_text(text, channel):
    """Convert STT text received from the emulator directly into model text."""
    global session_history
    clean = str(text or "").strip()
    if not clean or tokenizer is None or model is None:
        return ""
    inputs = tokenizer(f"User: {clean}\nAssistant:", return_tensors="pt").to(device)
    model.eval()
    with torch.no_grad():
        outputs = model.generate(
            **inputs,
            max_new_tokens=min(150, TRAINING_GENERATION_MAX_CFG),
            pad_token_id=tokenizer.eos_token_id,
            do_sample=True,
            temperature=0.75,
        )
    response = tokenizer.decode(
        outputs[0][inputs["input_ids"].shape[1]:], skip_special_tokens=True
    ).strip()
    if response:
        stamp = time.strftime("%Y-%m-%dT%H:%M:%S")
        interaction_log = f"\n[{stamp}] User ({channel}): {clean}\nAssistant: {response}\n"
        session_history += interaction_log
        mark_wake_consolidation_if_needed()
        append_memory_file(
            CHAT_LOG, interaction_log,
            what="headset emulator interaction",
            why="journal.txt owns chronological STT/TTS headset interactions",
        )
        update_gui_chat("HSET-IN", clean)
        update_gui_chat("HSET-OUT", response)
        publish_headset_output(response, source=channel)
        publish_vision_output(response, source=channel)
    return response


class HeadsetInputDaemon(threading.Thread):
    """One controllable daemon owning the emulator's TCP and UDP text inputs."""
    def __init__(self, tcp_host, tcp_port, udp_host, udp_port):
        super().__init__(daemon=True)
        self.tcp_host, self.tcp_port = tcp_host, tcp_port
        self.udp_host, self.udp_port = udp_host, udp_port
        self.stop_event = threading.Event()
        self.tcp_socket = None
        self.udp_socket = None

    def stop(self):
        self.stop_event.set()
        for sock in (self.tcp_socket, self.udp_socket):
            try:
                if sock:
                    sock.close()
            except Exception:
                pass

    def _handle_tcp_client(self, client):
        try:
            data = client.recv(65536).decode("utf-8", errors="ignore").strip()
            response = _headset_infer_text(data, "Headset Emulator TCP")
            if response:
                client.sendall(response.encode("utf-8"))
        except Exception:
            pass
        finally:
            try: client.close()
            except Exception: pass

    def run(self):
        try:
            self.tcp_socket = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
            self.tcp_socket.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
            self.tcp_socket.bind((self.tcp_host, self.tcp_port))
            self.tcp_socket.listen(5)
            self.tcp_socket.setblocking(False)

            self.udp_socket = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
            self.udp_socket.bind((self.udp_host, self.udp_port))
            self.udp_socket.setblocking(False)

            update_gui_chat(
                "SYS",
                f"Headset STT inputs UP: TCP {self.tcp_host}:{self.tcp_port} | UDP {self.udp_host}:{self.udp_port}",
            )
            while not self.stop_event.is_set():
                try:
                    ready, _, _ = select.select(
                        [self.tcp_socket, self.udp_socket], [], [], 0.5
                    )
                except (OSError, ValueError):
                    break
                for sock in ready:
                    if sock is self.tcp_socket:
                        try:
                            client, _ = self.tcp_socket.accept()
                            threading.Thread(
                                target=self._handle_tcp_client, args=(client,), daemon=True
                            ).start()
                        except OSError:
                            pass
                    elif sock is self.udp_socket:
                        try:
                            data, _ = self.udp_socket.recvfrom(65536)
                            decoded = data.decode("utf-8", errors="ignore").strip()
                            if decoded:
                                threading.Thread(
                                    target=_headset_infer_text,
                                    args=(decoded, "Headset Emulator UDP"), daemon=True,
                                ).start()
                        except OSError:
                            pass
        except Exception as exc:
            update_gui_chat("SYS", f"Headset STT input daemon failed: {exc}")
        finally:
            self.stop()


class HeadsetOutputHandler(BaseHTTPRequestHandler):
    def do_OPTIONS(self):
        self.send_response(200)
        self.send_header("Access-Control-Allow-Origin", "*")
        self.send_header("Access-Control-Allow-Methods", "GET, OPTIONS")
        self.end_headers()

    def do_GET(self):
        if self.path not in ("/", "/output", "/api/output"):
            self.send_response(404); self.end_headers(); return
        with HEADSET_OUTPUT_LOCK:
            payload = dict(HEADSET_OUTPUT_STATE)
        body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        self.send_response(200)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Access-Control-Allow-Origin", "*")
        self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, format, *args):
        pass


class HeadsetOutputDaemon(threading.Thread):
    """Controllable HTTP output feed for a text-to-speech headset emulator."""
    def __init__(self, host, port):
        super().__init__(daemon=True)
        self.host, self.port = host, port
        self.server = None

    def stop(self):
        server = self.server
        if server is not None:
            try: server.shutdown()
            except Exception: pass
            try: server.server_close()
            except Exception: pass

    def run(self):
        try:
            self.server = HTTPServer((self.host, self.port), HeadsetOutputHandler)
            update_gui_chat("SYS", f"Headset TTS output UP: HTTP {self.host}:{self.port}/output")
            self.server.serve_forever(poll_interval=0.5)
        except Exception as exc:
            update_gui_chat("SYS", f"Headset TTS output daemon failed: {exc}")
        finally:
            try:
                if self.server: self.server.server_close()
            except Exception: pass



# ── EXPERIMENTAL VISUAL / VIDEO SENSORY BRIDGE ──────────────────────────────
# EXPERIMENTAL / LARGELY UNTESTED. The runtime deliberately treats external
# image/video programs as translators between binary media and the model's
# native text language. No particular vision/generation package is required.
VISION_OUTPUT_LOCK = threading.Lock()
VISION_OUTPUT_STATE = {
    "sequence": 0, "text": "", "source": "boot", "timestamp": 0.0,
    "tcp_image": b"", "udp_image": b"",
}
vision_input_daemon = None
vision_output_daemon = None
video_transcription_daemon = None


def _run_binary_to_text(command, payload, channel="vision", suffix=".bin"):
    """Run an experimental binary-media -> UTF-8 text translator."""
    raw = bytes(payload or b"")
    cmd = str(command or "").strip()
    if not raw:
        return ""
    if not cmd:
        update_gui_chat("SYS", f"{channel}: converter command is blank; binary payload ignored")
        return ""
    tmp_path = None
    try:
        run_cmd, stdin_data = cmd, raw
        if "{input}" in run_cmd:
            fd, tmp_path = tempfile.mkstemp(prefix="aitech_vision_in_", suffix=suffix)
            with os.fdopen(fd, "wb") as f:
                f.write(raw)
            run_cmd = run_cmd.replace("{input}", shlex.quote(tmp_path))
            stdin_data = None
        result = subprocess.run(
            run_cmd, input=stdin_data, stdout=subprocess.PIPE,
            stderr=subprocess.PIPE, shell=True, timeout=300,
        )
        text = result.stdout.decode("utf-8", errors="ignore").strip()
        if not text:
            update_gui_chat("SYS", f"{channel}: converter returned no text")
        return text
    except Exception as exc:
        update_gui_chat("SYS", f"{channel} conversion failed: {exc}")
        return ""
    finally:
        if tmp_path:
            try: os.unlink(tmp_path)
            except OSError: pass



# ── PROGRAMMER / PROG STAGED PROJECT WORKSPACE (v33) ─────────────────────────

PROGRAMMER_PREFS_DEFAULT = """# AItech PROGRAMMER/PROG language-layout registry
# Add languages by copying one complete [language] section.
# Folder values are comma+space separated file types enclosed in brackets.
# qwen prompt provides the language-specific coding instruction for the active project.
# active projects uses curly braces around project folder names.

[asm]
source = [.asm, .s]
configure = [.sh, .ld, .lds, .txt]
build = [.o, .obj]
program = [binary, executable]
comments = [.asm, .s, .ld, .lds, .txt]
qwen prompt = You are the coding engine for an ASM project. Generate assembly for the project's recorded host OS/architecture and configured toolchain: use NASM-style .asm where appropriate and clang/GAS-style .s for macOS Apple Silicon when indicated. Respect AItech stage paths exactly. Never substitute Python, C, or another high-level language for ASM.
active projects = {}

[c]
source = [.c, .h]
configure = [.sh, .mk, Makefile, .cmake, .txt]
build = [.o, .obj]
program = [binary, executable]
comments = [.c, .h, .mk, .cmake, .txt]
qwen prompt = You are the coding engine for a C project. Generate C source and project configuration/build artifacts only in the declared AItech stage paths. Do not substitute another programming language unless explicitly requested.
active projects = {}

[java]
source = [.class]
configure = [.sh, .txt, .mf, MANIFEST.MF]
build = [.java]
program = [.jar]
comments = [.java, .class, .jar, .txt]
qwen prompt = You are the coding engine for a Java project using AItech's intentional layout: .java in build, .class in source after compilation, configuration in configure, and .jar in program. Do not normalize this layout.
active projects = {}

[bash]
source = []
configure = [.txt, .env]
build = []
program = [.sh]
comments = [.sh, .txt]
qwen prompt = You are the coding engine for a Bash project. Generate Bash/shell artifacts in the declared AItech stage paths. Do not substitute Python or another language unless explicitly requested.
active projects = {}

[python]
source = []
configure = [.txt, requirements.txt, pyproject.toml]
build = []
program = [.py]
comments = [.py, .txt, .toml]
qwen prompt = You are the coding engine for a Python project. Generate Python artifacts in the declared AItech stage paths and preserve project-specific comments/context.
active projects = {}
"""

def _ensure_programmer_prefs():
    os.makedirs(CODE_DIR,exist_ok=True)
    if not os.path.isfile(PROGRAMMER_PREFS):
        Path(PROGRAMMER_PREFS).write_text(PROGRAMMER_PREFS_DEFAULT,encoding="utf-8")

def _prefs_split_list(value,left="[",right="]"):
    value=str(value or "").strip()
    if value.startswith(left) and value.endswith(right):
        value=value[1:-1]
    if not value.strip():
        return []
    return [x.strip() for x in value.split(",") if x.strip()]

def _read_programmer_prefs():
    """Parse programmer.prefs while allowing developer-added language sections."""
    _ensure_programmer_prefs()
    result={}; current=None
    try:
        for raw in Path(PROGRAMMER_PREFS).read_text(encoding="utf-8",errors="ignore").splitlines():
            line=raw.strip()
            if not line or line.startswith("#"): continue
            if line.startswith("[") and line.endswith("]"):
                current=line[1:-1].strip().lower()
                if current:
                    result.setdefault(current,{"source":[],"configure":[],"build":[],"program":[],"comments":[],"qwen prompt":"","active projects":[]})
                continue
            if current and "=" in line:
                key,val=[x.strip() for x in line.split("=",1)]
                key=key.lower()
                if key in ("source","configure","build","program","comments"):
                    result[current][key]=_prefs_split_list(val,"[","]")
                elif key=="qwen prompt":
                    result[current][key]=val.strip().strip('"').strip("'")
                elif key=="active projects":
                    result[current][key]=_prefs_split_list(val,"{","}")
    except OSError:
        pass
    return result

def _write_programmer_active_projects(language,projects):
    """Rewrite only one language's active-project line; preserve all other prefs text."""
    _ensure_programmer_prefs()
    language=str(language or "").lower().strip()
    safe=[]; seen=set()
    for project in projects:
        project=_prog_safe_name(project)
        if project and project not in seen:
            seen.add(project); safe.append(project)
    lines=Path(PROGRAMMER_PREFS).read_text(encoding="utf-8",errors="ignore").splitlines()
    inside=False; found=False
    for i,line in enumerate(lines):
        stripped=line.strip()
        if stripped.startswith("[") and stripped.endswith("]"):
            section=stripped[1:-1].strip().lower()
            if inside and section!=language: break
            inside=(section==language)
            continue
        if inside and stripped.lower().startswith("active projects") and "=" in stripped:
            lines[i]="active projects = {"+", ".join(safe)+"}"
            found=True
            break
    if found:
        Path(PROGRAMMER_PREFS).write_text("\n".join(lines)+"\n",encoding="utf-8")
    return found

def _set_programmer_project_active(project,language=None,active=True):
    project=_prog_safe_name(project)
    if language is None:
        language=_prog_read_metadata(project).get("language","")
    language=_prog_language(language)
    prefs=_read_programmer_prefs()
    if language not in prefs:
        return False,f"Language [{language}] is not present in programmer.prefs."
    projects=list(prefs[language].get("active projects",[]))
    if active and project not in projects:
        projects.append(project)
    if not active:
        projects=[x for x in projects if x!=project]
    if not _write_programmer_active_projects(language,projects):
        return False,f"Could not update active projects for [{language}]."
    return True,("activated" if active else "deactivated")

def _programmer_layout(language):
    language=_prog_language(language)
    return _read_programmer_prefs().get(language)

import math

PROGRAMMER_LANGUAGE_ALIASES = {
    "asm":"asm","assembly":"asm","nasm":"asm",
    "c":"c","cc":"c",
    "java":"java","jar":"java",
    "bash":"bash","sh":"bash","shell":"bash",
    "python":"python","py":"python",
}

def _prog_safe_name(name):
    clean=re.sub(r"[^A-Za-z0-9._-]+","_",str(name or "").strip()).strip("._-")
    return clean[:81] or "project"

def _prog_language(lang):
    raw=str(lang or "generic").lower().strip()
    mapped=PROGRAMMER_LANGUAGE_ALIASES.get(raw,raw or "generic")
    prefs=_read_programmer_prefs()
    if mapped in prefs: return mapped
    if raw in prefs: return raw
    return mapped

def _prog_paths(project):
    project=_prog_safe_name(project)
    return {
        "source":os.path.join(CODE_SOURCE_DIR,project),
        "configure":os.path.join(CODE_CONFIGURE_DIR,project),
        "build":os.path.join(CODE_BUILD_DIR,project),
        "program":os.path.join(CODE_PROGRAM_DIR,project),
        "comments":os.path.join(CODE_COMMENTS_DIR,project),
    }

def _prog_read_metadata(project):
    for stage,path in _prog_paths(project).items():
        meta=os.path.join(path,"aitech_project.json")
        try:
            if os.path.isfile(meta):
                return json.loads(Path(meta).read_text(encoding="utf-8",errors="ignore"))
        except Exception:
            pass
    return {}

def _prog_write_metadata(project,meta):
    for path in _prog_paths(project).values():
        os.makedirs(path,exist_ok=True)
        try:
            Path(os.path.join(path,"aitech_project.json")).write_text(json.dumps(meta,indent=2)+"\n",encoding="utf-8")
        except OSError:
            pass

def _prog_write_if_missing(path,content,executable=False):
    if os.path.exists(path):
        return
    Path(path).parent.mkdir(parents=True,exist_ok=True)
    Path(path).write_text(content,encoding="utf-8")
    if executable:
        try: os.chmod(path,0o755)
        except OSError: pass

def _prog_build_script(project,language):
    root='ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../../.." && pwd)"\n'
    if language=="asm":
        host_os=sys.platform.lower()
        host_arch=(os.uname().machine.lower() if hasattr(os,"uname") else "")
        if host_os=="darwin" and host_arch in ("arm64","aarch64"):
            return "#!/usr/bin/env bash\nset -e\n"+root+(
                f'SRC="$ROOT/code/source/{project}/main.s"\n'
                f'OBJ="$ROOT/code/build/{project}/main.o"\n'
                f'OUT="$ROOT/code/program/{project}/{project}"\n'
                'mkdir -p "$(dirname "$OBJ")" "$(dirname "$OUT")"\n'
                'clang -arch arm64 -c "$SRC" -o "$OBJ"\n'
                'clang -arch arm64 "$OBJ" -o "$OUT"\nchmod +x "$OUT"\necho "$OUT"\n'
            )
        if host_os=="darwin":
            return "#!/usr/bin/env bash\nset -e\n"+root+(
                f'SRC="$ROOT/code/source/{project}/main.asm"\n'
                f'OBJ="$ROOT/code/build/{project}/main.o"\n'
                f'OUT="$ROOT/code/program/{project}/{project}"\n'
                'mkdir -p "$(dirname "$OBJ")" "$(dirname "$OUT")"\n'
                'nasm -f macho64 "$SRC" -o "$OBJ"\n'
                'clang "$OBJ" -o "$OUT"\nchmod +x "$OUT"\necho "$OUT"\n'
            )
        return "#!/usr/bin/env bash\nset -e\n"+root+(
            f'SRC="$ROOT/code/source/{project}/main.asm"\n'
            f'OBJ="$ROOT/code/build/{project}/main.o"\n'
            f'OUT="$ROOT/code/program/{project}/{project}"\n'
            'mkdir -p "$(dirname "$OBJ")" "$(dirname "$OUT")"\n'
            'nasm -f elf64 "$SRC" -o "$OBJ"\n'
            'ld "$OBJ" -o "$OUT"\nchmod +x "$OUT"\necho "$OUT"\n'
        )
    if language=="c":
        return "#!/usr/bin/env bash\nset -e\n"+root+(
            f'SRC="$ROOT/code/source/{project}/main.c"\n'
            f'OBJ="$ROOT/code/build/{project}/main.o"\n'
            f'OUT="$ROOT/code/program/{project}/{project}"\n'
            'mkdir -p "$(dirname "$OBJ")" "$(dirname "$OUT")"\n'
            'cc -c "$SRC" -o "$OBJ"\n'
            'cc "$OBJ" -o "$OUT"\nchmod +x "$OUT"\necho "$OUT"\n'
        )
    if language=="java":
        return "#!/usr/bin/env bash\nset -e\n"+root+(
            f'JAVA="$ROOT/code/build/{project}/Main.java"\n'
            f'CLASSDIR="$ROOT/code/source/{project}"\n'
            f'OUT="$ROOT/code/program/{project}/{project}.jar"\n'
            f'MANIFEST="$ROOT/code/configure/{project}/MANIFEST.MF"\n'
            'mkdir -p "$CLASSDIR" "$(dirname "$OUT")"\n'
            'javac -d "$CLASSDIR" "$JAVA"\n'
            "printf 'Main-Class: Main\\n' > \"$MANIFEST\"\n"
            'jar cfm "$OUT" "$MANIFEST" -C "$CLASSDIR" .\n'
            'echo "$OUT"\n'
        )
    return ""

def _prog_scaffold(project,language):
    project=_prog_safe_name(project); language=_prog_language(language)
    layout=_programmer_layout(language)
    if layout is None:
        raise ValueError(f"Language [{language}] is not configured in programmer.prefs. Add a section using the existing pattern first.")
    paths=_prog_paths(project)
    for path in paths.values(): os.makedirs(path,exist_ok=True)
    meta={"project":project,"language":language,"pipeline":["source","configure","build","program","comments"],
          "created":time.strftime("%Y-%m-%dT%H:%M:%S"),"layout_policy":"AItech programmer/prog v36","programmer_prefs_layout":layout,"processed_tokens":0,"token_events":0,"project_valuation":_prog_project_valuation(0,0)}

    if language=="asm":
        host_os=sys.platform.lower()
        host_arch=(os.uname().machine.lower() if hasattr(os,"uname") else "")
        meta["host_os"]=host_os; meta["host_arch"]=host_arch
        if host_os=="darwin" and host_arch in ("arm64","aarch64"):
            meta["artifacts"]={"source":"main.s","configure":"build.sh","build":"main.o","program":project,"comments":"artifact/context notes by referenced file type"}
            meta["asm_toolchain"]="clang arm64 assembler/linker"
            _prog_write_if_missing(os.path.join(paths["source"],"main.s"),
                ".text\n.globl _main\n.p2align 2\n_main:\n    mov w0, #0\n    ret\n")
        else:
            meta["artifacts"]={"source":"main.asm","configure":"build.sh","build":"main.o","program":project,"comments":"artifact/context notes by referenced file type"}
            meta["asm_toolchain"]="NASM + linker"
            _prog_write_if_missing(os.path.join(paths["source"],"main.asm"),
                "global _start\nsection .text\n_start:\n    mov rax, 60\n    xor rdi, rdi\n    syscall\n")
        _prog_write_if_missing(os.path.join(paths["configure"],"build.sh"),_prog_build_script(project,language),True)
    elif language=="c":
        meta["artifacts"]={"source":"main.c","configure":"build.sh","build":"main.o","program":project,"comments":"artifact/context notes by referenced file type"}
        _prog_write_if_missing(os.path.join(paths["source"],"main.c"),
            '#include <stdio.h>\nint main(void){ puts("AItech programmer project"); return 0; }\n')
        _prog_write_if_missing(os.path.join(paths["configure"],"build.sh"),_prog_build_script(project,language),True)
    elif language=="java":
        meta["artifacts"]={"build":"Main.java","source":"Main.class","configure":"build.sh + dependencies.txt","program":project+".jar","comments":"Java/class/jar/context notes"}
        meta["java_layout_note"]="Intentional AItech layout: .java in build; .class in source; .jar in program."
        _prog_write_if_missing(os.path.join(paths["build"],"Main.java"),
            'public class Main { public static void main(String[] args) { System.out.println("AItech programmer project"); } }\n')
        _prog_write_if_missing(os.path.join(paths["configure"],"dependencies.txt"),
            "Prerequisites: JDK with javac and jar on PATH.\nAItech layout: build/Main.java -> source/Main.class -> program/"+project+".jar\n")
        _prog_write_if_missing(os.path.join(paths["configure"],"build.sh"),_prog_build_script(project,language),True)
    elif language=="bash":
        meta["artifacts"]={"program":project+".sh","configure":"dependencies.txt","comments":"script/context notes"}
        _prog_write_if_missing(os.path.join(paths["program"],project+".sh"),
            '#!/usr/bin/env bash\necho "AItech programmer project"\n',True)
        _prog_write_if_missing(os.path.join(paths["configure"],"dependencies.txt"),
            "Bash is directly runnable; its executable script belongs in program/. Source/build stages may remain empty unless the project needs generated intermediates.\n")
    elif language=="python":
        meta["artifacts"]={"program":project+".py","configure":"requirements.txt","comments":"Python/context notes"}
        _prog_write_if_missing(os.path.join(paths["program"],project+".py"),
            '#!/usr/bin/env python3\nprint("AItech programmer project")\n',True)
        _prog_write_if_missing(os.path.join(paths["configure"],"requirements.txt"),"")
    else:
        meta["artifacts"]={stage:", ".join(layout.get(stage,[])) for stage in ("source","configure","build","program","comments")}
        guide=[
            f"Language: {language}",
            "This language is configured through AItech/code/programmer.prefs.",
            *[f"{stage} = [{', '.join(layout.get(stage,[]))}]" for stage in ("source","configure","build","program","comments")],
            "Add project-specific generators/linkers/build instructions here without changing programmer.prefs unless the language-wide layout changes.",
        ]
        _prog_write_if_missing(os.path.join(paths["configure"],"README.txt"),"\n".join(guide)+"\n")
    _prog_write_metadata(project,meta)
    _prog_write_if_missing(
        os.path.join(paths["comments"],"README.txt"),
        "AItech PROGRAMMER project-context memory.\n"
        "Store notes in files named for the referenced file/artifact type, for example java.comments.txt, c.comments.txt, asm.comments.txt, jar.comments.txt, or general.comments.txt.\n"
        "Useful entries include code snippets, why a feature exists, file/module relationships, removed-feature rationale, replacement behavior, and restoration instructions/context.\n"
        "Command shortcut: prog comment <project> <filetype> <note>\n"
    )
    _set_programmer_project_active(project,language,True)
    _prog_record_tokens(project,1,"project_creation","initial project registration")
    return _prog_read_metadata(project) or meta



def _prog_token_ledger_path(project):
    return os.path.join(_prog_paths(project)["comments"],"token_ledger.json")

def _prog_load_token_ledger(project):
    project=_prog_safe_name(project)
    path=_prog_token_ledger_path(project)
    default={
        "project":project,
        "processed_tokens":0,
        "events":0,
        "last_update":None,
        "by_activity":{},
        "valuation":{"token_attention_score":0.0,"interpretation":"no recorded model processing yet"},
    }
    try:
        if os.path.isfile(path):
            data=json.loads(Path(path).read_text(encoding="utf-8",errors="ignore"))
            if isinstance(data,dict):
                default.update(data)
    except Exception:
        pass
    return default

def _prog_project_valuation(processed_tokens,events):
    """
    Attention-derived valuation signal, not a quality judgment.
    Log scaling prevents huge projects from dominating only because they are huge.
    """
    processed=max(0,int(processed_tokens or 0))
    events=max(0,int(events or 0))
    score=round(math.log10(processed+1)*10.0 + min(events,1000)*0.01,4)
    if processed<=0:
        meaning="no recorded model processing yet"
    elif processed<1000:
        meaning="lightly processed / early project context"
    elif processed<10000:
        meaning="established project context"
    elif processed<100000:
        meaning="deeply processed project context"
    else:
        meaning="very high accumulated model attention"
    return {"token_attention_score":score,"interpretation":meaning}

def _prog_record_tokens(project,token_count,activity="interaction",note=""):
    project=_prog_safe_name(project)
    try:
        token_count=max(0,int(token_count))
    except Exception:
        token_count=0
    if token_count<=0:
        return _prog_load_token_ledger(project)
    ledger=_prog_load_token_ledger(project)
    ledger["processed_tokens"]=int(ledger.get("processed_tokens",0))+token_count
    ledger["events"]=int(ledger.get("events",0))+1
    by=dict(ledger.get("by_activity") or {})
    by[activity]=int(by.get(activity,0))+token_count
    ledger["by_activity"]=by
    ledger["last_update"]=time.strftime("%Y-%m-%dT%H:%M:%S")
    ledger["valuation"]=_prog_project_valuation(ledger["processed_tokens"],ledger["events"])
    if note:
        ledger["last_note"]=str(note)[:500]
    path=_prog_token_ledger_path(project)
    os.makedirs(os.path.dirname(path),exist_ok=True)
    try:
        Path(path).write_text(json.dumps(ledger,indent=2)+"\n",encoding="utf-8")
    except OSError:
        pass
    # Mirror the current totals into project metadata in every stage.
    meta=_prog_read_metadata(project)
    if meta:
        meta["processed_tokens"]=ledger["processed_tokens"]
        meta["token_events"]=ledger["events"]
        meta["project_valuation"]=ledger["valuation"]
        _prog_write_metadata(project,meta)
    return ledger

def _prog_estimate_tokens(text):
    """Use the active tokenizer when available; otherwise fall back to a conservative text estimate."""
    value=str(text or "")
    if not value:
        return 0
    tok=globals().get("tokenizer")
    if tok is not None:
        try:
            return len(tok.encode(value,add_special_tokens=False))
        except Exception:
            pass
    # Approximate ~4 characters/token for ordinary source/prose if tokenizer is unavailable.
    return max(1,(len(value)+3)//4)

def _prog_record_text_tokens(project,text,activity="interaction",note=""):
    return _prog_record_tokens(project,_prog_estimate_tokens(text),activity,note)


def _prog_session_path(project):
    return os.path.join(_prog_paths(project)["comments"],"project_session.json")

def _prog_session_load(project):
    project=_prog_safe_name(project)
    meta=_prog_read_metadata(project)
    data={
        "project":project,
        "language":meta.get("language",""),
        "status":"stopped",
        "opened_at":None,
        "updated_at":None,
        "last_operation":"none",
        "last_error":"",
        "progress":0,
        "progress_label":"IDLE",
        "last_updated_file":"",
        "last_updated_time":"",
    }
    try:
        path=_prog_session_path(project)
        if os.path.isfile(path):
            loaded=json.loads(Path(path).read_text(encoding="utf-8",errors="ignore"))
            if isinstance(loaded,dict): data.update(loaded)
    except Exception:
        pass
    return data

def _prog_latest_file(project):
    latest_path=""; latest_mtime=0.0
    for stage,path in _prog_paths(project).items():
        if stage=="comments":
            ignored={"aitech_project.json","token_ledger.json","project_session.json"}
        else:
            ignored={"aitech_project.json"}
        try:
            for root,_,files in os.walk(path):
                for name in files:
                    if name in ignored: continue
                    candidate=os.path.join(root,name)
                    try: mt=os.path.getmtime(candidate)
                    except OSError: continue
                    if mt>latest_mtime:
                        latest_mtime=mt
                        latest_path=candidate
        except OSError:
            pass
    if not latest_path:
        return "",""
    try: rel=os.path.relpath(latest_path,CODE_DIR)
    except Exception: rel=latest_path
    return rel,time.strftime("%Y-%m-%d %H:%M:%S",time.localtime(latest_mtime))

def _prog_session_update(project,**changes):
    project=_prog_safe_name(project)
    data=_prog_session_load(project)
    data.update(changes)
    data["project"]=project
    meta=_prog_read_metadata(project)
    if meta: data["language"]=meta.get("language",data.get("language",""))
    data["updated_at"]=time.strftime("%Y-%m-%dT%H:%M:%S")
    last_file,last_time=_prog_latest_file(project)
    if last_file:
        data["last_updated_file"]=last_file
        data["last_updated_time"]=last_time
    path=_prog_session_path(project)
    os.makedirs(os.path.dirname(path),exist_ok=True)
    try: Path(path).write_text(json.dumps(data,indent=2)+"\n",encoding="utf-8")
    except OSError: pass
    return data

def _prog_project_open(project):
    state=_prog_session_load(project)
    return state.get("status")=="running"

def _prog_start_project(project,resume=False):
    global programmer_mode_enabled, active_programmer_project, current_mode, mode_history
    project=_prog_safe_name(project)
    meta=_prog_read_metadata(project)
    if not meta:
        return False,f"No project metadata found for {project}."
    previous=_prog_session_load(project)
    status="running"
    state=_prog_session_update(
        project,status=status,
        opened_at=(previous.get("opened_at") or time.strftime("%Y-%m-%dT%H:%M:%S")),
        last_operation=("resume" if resume else "start"),
        last_error="",
        progress=0,progress_label=("RESUMED" if resume else "STARTED")
    )
    _set_programmer_project_active(project,meta.get("language"),True)
    active_programmer_project=project
    programmer_mode_enabled=True
    current_mode="programmer"
    if not mode_history or mode_history[-1]!="programmer":
        mode_history.append("programmer")
    _prog_gui_update(project,0,state["progress_label"])
    return True,state

def _prog_pause_project(project):
    global active_programmer_project, programmer_mode_enabled
    project=_prog_safe_name(project)
    if not _prog_read_metadata(project):
        return False,f"No project metadata found for {project}."
    state=_prog_session_update(project,status="paused",last_operation="pause",progress=0,progress_label="PAUSED")
    active_programmer_project=project
    programmer_mode_enabled=True
    _prog_gui_update(project,0,"PAUSED")
    return True,state

def _prog_stop_project(project):
    global active_programmer_project, programmer_mode_enabled, current_mode
    project=_prog_safe_name(project)
    meta=_prog_read_metadata(project)
    if not meta:
        return False,f"No project metadata found for {project}."
    state=_prog_session_update(project,status="stopped",last_operation="stop",progress=0,progress_label="STOPPED")
    _set_programmer_project_active(project,meta.get("language"),False)
    if active_programmer_project==project:
        active_programmer_project=None
    programmer_mode_enabled=False
    if current_mode=="programmer":
        current_mode=mode_history[-2] if len(mode_history)>1 else "normal"
    _prog_gui_update(project,0,"STOPPED")
    return True,state

def _prog_language_prompt(project):
    meta=_prog_read_metadata(project)
    language=str(meta.get("language","")).lower()
    layout=_programmer_layout(language) or {}
    prompt=str(layout.get("qwen prompt","") or "").strip()
    if not prompt:
        prompt=f"You are the coding engine for a {language} project. Generate only artifacts appropriate to {language} and use only the declared AItech project stage paths."
    return prompt

def _prog_allowed_filename(stage,filename,layout):
    filename=os.path.basename(filename)
    if not filename or filename in (".",".."): return False
    allowed=layout.get(stage,[]) or []
    if not allowed:
        return stage=="comments"
    lower=filename.lower()
    for item in allowed:
        item=str(item).strip()
        if not item: continue
        if item.startswith(".") and lower.endswith(item.lower()): return True
        if filename==item: return True
        if item.lower() in ("binary","executable") and "." not in filename: return True
    # configure intentionally may need helper scripts or text-like files generated
    # from a language-specific prompt; source/build/program remain strict.
    return stage=="configure" and any(filename.endswith(ext) for ext in (".sh",".txt",".md",".json",".toml",".mk",".cmake",".mf",".env"))

def _prog_generation_prompt(project,developer_request):
    project=_prog_safe_name(project)
    meta=_prog_read_metadata(project)
    if not meta:
        raise ValueError(f"No project metadata found for {project}.")
    language=str(meta.get("language","")).lower()
    layout=_programmer_layout(language) or {}
    paths=_prog_paths(project)
    comments=_prog_read_comments(project,6000)
    return f"""<AItechProgrammerProject>
PROJECT={project}
LANGUAGE={language}
HOST_OS={meta.get('host_os',sys.platform)}
HOST_ARCH={meta.get('host_arch',(os.uname().machine if hasattr(os,'uname') else 'unknown'))}
TOOLCHAIN={meta.get('asm_toolchain','language default')}
SESSION_STATUS={_prog_session_load(project).get('status')}
ROOT={CODE_DIR}
SOURCE={paths['source']}
CONFIGURE={paths['configure']}
BUILD={paths['build']}
PROGRAM={paths['program']}
COMMENTS={paths['comments']}
LAYOUT_SOURCE={layout.get('source',[])}
LAYOUT_CONFIGURE={layout.get('configure',[])}
LAYOUT_BUILD={layout.get('build',[])}
LAYOUT_PROGRAM={layout.get('program',[])}
LAYOUT_COMMENTS={layout.get('comments',[])}
LANGUAGE_QWEN_PROMPT={_prog_language_prompt(project)}

HARD CONTRACT:
- The request is about PROJECT={project} and LANGUAGE={language}.
- Do not silently substitute another programming language.
- Do not write outside this project's five folders.
- Return every editable file to create/update using EXACTLY:
  <progfile stage="source|configure|build|program|comments" path="relative_filename">FILE CONTENT</progfile>
- path must be relative and must not contain .. or an absolute path.
- Respect programmer.prefs file-type placement for this language.
- Do not claim a file was written unless you emitted a progfile record.
- Build artifacts such as .o/.class/.jar/binaries should normally be produced by build commands rather than fabricated as text.
- Existing project comments are historical context and should be consulted when restoring behavior.

PROJECT COMMENTS:
{comments}
</AItechProgrammerProject>

<DeveloperRequest>
{developer_request}
<${DEV_KERNEL}eloperRequest>
"""


def _prog_candidate_path(project):
    return os.path.join(_prog_paths(project)["comments"],"pending_generation.json")

def _prog_save_candidate(project,response_text,request="",status="pending",source="generation"):
    project=_prog_safe_name(project)
    data={
        "project":project,
        "language":_prog_read_metadata(project).get("language",""),
        "response":str(response_text or ""),
        "request":str(request or ""),
        "status":status,
        "source":source,
        "updated_at":time.strftime("%Y-%m-%dT%H:%M:%S"),
    }
    path=_prog_candidate_path(project)
    os.makedirs(os.path.dirname(path),exist_ok=True)
    try: Path(path).write_text(json.dumps(data,indent=2)+"\n",encoding="utf-8")
    except OSError: pass
    return data

def _prog_load_candidate(project):
    project=_prog_safe_name(project)
    try:
        path=_prog_candidate_path(project)
        if os.path.isfile(path):
            data=json.loads(Path(path).read_text(encoding="utf-8",errors="ignore"))
            if isinstance(data,dict): return data
    except Exception:
        pass
    return {}

def _prog_candidate_code(text):
    """Extract the developer-visible code body while preserving raw code when no fence exists."""
    raw=str(text or "").strip()
    if not raw: return ""
    fenced=re.findall(r"```(?:[A-Za-z0-9_+.-]+)?\s*\n(.*?)```",raw,re.S)
    if fenced:
        return max(fenced,key=len).strip()
    # Remove common assistant framing but do not rewrite the candidate.
    lines=raw.splitlines()
    while lines and lines[0].strip().lower().startswith(("here is","here's","sure","certainly")):
        lines.pop(0)
    return "\n".join(lines).strip()

def _prog_primary_editable_target(project):
    project=_prog_safe_name(project)
    meta=_prog_read_metadata(project)
    language=str(meta.get("language","")).lower()
    artifacts=meta.get("artifacts") or {}
    paths=_prog_paths(project)
    if language=="asm":
        name=artifacts.get("source") or ("main.s" if meta.get("host_os")=="darwin" and meta.get("host_arch") in ("arm64","aarch64") else "main.asm")
        return "source",str(name)
    if language=="c":
        return "source",str(artifacts.get("source") or "main.c")
    if language=="java":
        return "build",str(artifacts.get("build") or "Main.java")
    if language=="bash":
        return "program",str(artifacts.get("program") or (project+".sh"))
    if language=="python":
        return "program",str(artifacts.get("program") or (project+".py"))
    layout=_programmer_layout(language) or {}
    # For custom languages, pick the first concrete extension in source, then build/program.
    for stage in ("source","build","program"):
        for item in layout.get(stage,[]) or []:
            if str(item).startswith("."):
                return stage,"main"+str(item)
    return "source","main.txt"


def _prog_existing_editable_files(project):
    project=_prog_safe_name(project)
    layout=_programmer_layout(_prog_read_metadata(project).get("language","")) or {}
    found=[]
    ignored={"aitech_project.json","token_ledger.json","project_session.json","pending_generation.json","README.txt"}
    for stage in ("source","configure","build","program","comments"):
        root=_prog_paths(project)[stage]
        try:
            for walk_root,_,files in os.walk(root):
                for name in files:
                    if name in ignored: continue
                    rel=os.path.relpath(os.path.join(walk_root,name),root)
                    if _prog_allowed_filename(stage,name,layout):
                        found.append((stage,rel))
        except OSError:
            pass
    return found

def _prog_candidate_target(project,candidate):
    """
    Resolve the destination only when the candidate already supplies one or the
    developer's request clearly refers to an existing project file.

    Return (stage, relpath, needs_filename).
    """
    project=_prog_safe_name(project)
    response=str(candidate.get("response","") or "")
    records=re.findall(r'<progfile\s+stage="([^"]+)"\s+path="([^"]+)">(.*?)</progfile>',response,re.S|re.I)
    if records:
        # The model already supplied a filename. Validation still happens later.
        stage,rel,_=records[0]
        return stage.strip().lower(),rel.strip().replace("\\","/"),False

    # A rewrite is explicitly based on the project's current primary artifact,
    # therefore it is a modification rather than an unnamed new file.
    if str(candidate.get("source","")).lower()=="rewrite":
        stage,rel=_prog_primary_editable_target(project)
        return stage,rel,False

    request=str(candidate.get("request","") or "")
    request_lower=request.lower()
    existing=_prog_existing_editable_files(project)

    # If the developer explicitly named an existing filename/path in the
    # generating request, resolve it as a modification.
    matches=[]
    for stage,rel in existing:
        base=os.path.basename(rel)
        if base.lower() in request_lower or rel.lower() in request_lower:
            matches.append((stage,rel))
    if len(matches)==1:
        return matches[0][0],matches[0][1],False

    # Verbs that strongly imply editing may use the sole existing primary
    # editable artifact, but only when the target is unambiguous.
    edit_words=("modify","update","fix","debug","repair","change","edit","refactor","rewrite")
    if any(word in request_lower for word in edit_words):
        primary_stage,primary_rel=_prog_primary_editable_target(project)
        primary_path=os.path.join(_prog_paths(project)[primary_stage],primary_rel)
        if os.path.isfile(primary_path):
            return primary_stage,primary_rel,False

    # Initial raw generation has no trustworthy filename. The developer chooses.
    return None,None,True

def _prog_stage_for_new_filename(project,filename):
    """Choose the unique stage allowed by programmer.prefs for a new filename."""
    project=_prog_safe_name(project)
    filename=os.path.basename(str(filename or "").strip())
    if not filename:
        return None,"Filename is empty."
    if filename in (".","..") or "/" in filename or "\\" in filename:
        return None,"Use a filename only, not a path."
    layout=_programmer_layout(_prog_read_metadata(project).get("language","")) or {}
    matches=[]
    for stage in ("source","configure","build","program","comments"):
        if _prog_allowed_filename(stage,filename,layout):
            matches.append(stage)
    # Prefer the language's normal editable stages when generic configure rules
    # would otherwise make a source filename appear ambiguous.
    preferred=[s for s in ("source","build","program") if s in matches]
    if len(preferred)==1:
        return preferred[0],None
    if len(matches)==1:
        return matches[0],None
    if not matches:
        return None,f"Filename {filename} does not match this language's programmer.prefs layout."
    return None,f"Filename {filename} is ambiguous across stages: {', '.join(matches)}."

def _prog_inject_wrapper(project,stage,rel,response_text):
    """Construct the missing canonical progfile envelope before validation/write."""
    body=_prog_candidate_code(response_text)
    if not body:
        return ""
    return f'<progfile stage="{stage}" path="{rel}">\n{body.rstrip()}\n</progfile>'

def _prog_write_candidate(project,filename=None):
    project=_prog_safe_name(project)
    if not _prog_project_open(project):
        return False,f"Project {project} is not running. Use prog resume {project}."
    candidate=_prog_load_candidate(project)
    response=str(candidate.get("response","") or "")
    if not response:
        return False,"No pending generation candidate exists."

    stage,rel,needs_filename=_prog_candidate_target(project,candidate)
    if needs_filename:
        if not filename:
            return False,{
                "need_filename":True,
                "message":"Pending candidate is an unnamed new file. Enter the filename to commit it.",
                "language":_prog_read_metadata(project).get("language",""),
                "layout":_programmer_layout(_prog_read_metadata(project).get("language","")) or {},
            }
        rel=os.path.basename(str(filename).strip())
        stage,error=_prog_stage_for_new_filename(project,rel)
        if error:
            return False,error

    layout=_programmer_layout(_prog_read_metadata(project).get("language","")) or {}
    if stage not in ("source","configure","build","program","comments"):
        return False,f"Unknown project stage: {stage}"
    if rel.startswith("/") or rel.startswith("~") or ".." in Path(rel).parts:
        return False,f"Unsafe project filename/path: {rel}"
    if not _prog_allowed_filename(stage,os.path.basename(rel),layout):
        return False,f"{stage}/{rel} conflicts with programmer.prefs."

    # If the model omitted the envelope, inject it manually. The result then
    # passes through the exact same structured validator used by normal Qwen
    # generation instead of bypassing that safety/path contract.
    records=re.findall(r'<progfile\s+stage="([^"]+)"\s+path="([^"]+)">(.*?)</progfile>',response,re.S|re.I)
    if records:
        wrapped=response
    else:
        wrapped=_prog_inject_wrapper(project,stage,rel,response)
        if not wrapped:
            return False,"Pending candidate contains no writable code."
        candidate["response"]=wrapped
        candidate["wrapper_injected"]=True
        candidate["wrapper_injected_at"]=time.strftime("%Y-%m-%dT%H:%M:%S")
        candidate["resolved_stage"]=stage
        candidate["resolved_filename"]=rel
        try: Path(_prog_candidate_path(project)).write_text(json.dumps(candidate,indent=2)+"\n",encoding="utf-8")
        except OSError: pass

    _prog_gui_update(project,25,f"VALIDATING WRITE {stage}/{rel}")
    ok,details=_prog_apply_generation(project,wrapped)
    if not ok:
        return False,"; ".join(str(x) for x in details)

    written_match=None
    expected=os.path.join(stage,project,rel)
    for detail in details:
        if str(detail).replace("\\","/").endswith(f"{stage}/{project}/{rel}".replace("\\","/")):
            written_match=str(detail)
            break
    candidate=_prog_load_candidate(project) or candidate
    candidate["status"]="written"
    candidate["written_to"]=written_match or expected
    candidate["written_at"]=time.strftime("%Y-%m-%dT%H:%M:%S")
    try: Path(_prog_candidate_path(project)).write_text(json.dumps(candidate,indent=2)+"\n",encoding="utf-8")
    except OSError: pass
    _prog_session_update(project,last_operation="candidate write",last_error="",progress=100,progress_label="WRITE COMPLETE")
    _prog_gui_update(project,100,"WRITE COMPLETE",compiler_output=f"Wrote candidate -> {candidate['written_to']}")
    return True,candidate["written_to"]

def _prog_project_file_context(project,max_chars=18000):
    project=_prog_safe_name(project)
    chunks=[]; used=0
    ignored={"aitech_project.json","token_ledger.json","project_session.json","pending_generation.json"}
    for stage,path in _prog_paths(project).items():
        try:
            for root,_,files in os.walk(path):
                for name in sorted(files):
                    if name in ignored: continue
                    fp=os.path.join(root,name)
                    try:
                        body=Path(fp).read_text(encoding="utf-8",errors="ignore")
                    except Exception:
                        continue
                    rel=os.path.relpath(fp,CODE_DIR)
                    block=f"\n--- EXISTING {rel} ---\n{body}\n"
                    if used+len(block)>max_chars:
                        remaining=max_chars-used
                        if remaining>200: chunks.append(block[:remaining])
                        return "".join(chunks)
                    chunks.append(block); used+=len(block)
        except OSError:
            pass
    return "".join(chunks)

def _prog_rewrite_candidate(project,instructions):
    project=_prog_safe_name(project)
    if not _prog_project_open(project):
        return False,f"Project {project} is not running. Use prog resume {project}."
    candidate=_prog_load_candidate(project)
    previous=str(candidate.get("response","") or "")
    if not previous:
        return False,"No previous generated candidate exists to rewrite."
    instructions=str(instructions or "").strip()
    if not instructions:
        return False,"Usage: rewrite <instructions>"
    meta=_prog_read_metadata(project)
    language=meta.get("language","")
    context=_prog_project_file_context(project)
    prompt=f"""<AItechProgrammerRewrite>
PROJECT={project}
LANGUAGE={language}
LANGUAGE_QWEN_PROMPT={_prog_language_prompt(project)}
PRIMARY_TARGET={_prog_primary_editable_target(project)}
The developer is debugging/revising the most recent candidate.
Compare the candidate against the project's current files and comments.
Apply the rewrite instructions while preserving the project's language, host/toolchain, folder conventions, and intended behavior.
Return ONLY the complete revised candidate source text for the primary editable artifact. Do not use markdown fences and do not emit <progfile> tags.

<PreviousCandidate>
{previous}
</PreviousCandidate>

<ProjectFiles>
{context}
</ProjectFiles>

<RewriteInstructions>
{instructions}
</RewriteInstructions>
</AItechProgrammerRewrite>"""
    _prog_session_update(project,last_operation="rewrite",last_error="",progress=10,progress_label="REWRITE START")
    _prog_gui_update(project,10,"REWRITE START")
    _prog_record_text_tokens(project,instructions,"rewrite_instruction","developer rewrite")
    try:
        _prog_gui_update(project,35,"QWEN REWRITING")
        reply=ping_qwen(prompt,explicit=True)
    except Exception as exc:
        msg=str(exc)
        _prog_session_update(project,last_operation="rewrite",last_error=msg,progress=0,progress_label="REWRITE ERROR")
        _prog_gui_update(project,0,"REWRITE ERROR",compiler_output=msg,error=msg)
        return False,msg
    _prog_save_candidate(project,reply,request=instructions,status="pending",source="rewrite")
    _prog_record_text_tokens(project,reply,"rewrite_output","rewritten candidate")
    _prog_session_update(project,last_operation="rewrite",last_error="",progress=100,progress_label="REWRITE CANDIDATE READY")
    _prog_gui_update(project,100,"REWRITE CANDIDATE READY",compiler_output=reply)
    return True,reply

def _prog_apply_generation(project,response_text):
    project=_prog_safe_name(project)
    meta=_prog_read_metadata(project)
    language=str(meta.get("language","")).lower()
    layout=_programmer_layout(language) or {}
    records=re.findall(r'<progfile\s+stage="([^"]+)"\s+path="([^"]+)">(.*?)</progfile>',str(response_text),re.S|re.I)
    if not records:
        return False,["Qwen returned no <progfile> records; no project files were changed."]
    written=[]; errors=[]
    total=len(records)
    for index,(stage,rel,body) in enumerate(records,1):
        stage=stage.strip().lower()
        rel=rel.strip().replace("\\","/")
        pct=min(90,20+int(index/max(1,total)*65))
        _prog_gui_update(project,pct,f"WRITING {stage}/{rel}")
        if stage not in ("source","configure","build","program","comments"):
            errors.append(f"rejected unknown stage: {stage}")
            continue
        if rel.startswith("/") or rel.startswith("~") or ".." in Path(rel).parts:
            errors.append(f"rejected unsafe path: {rel}")
            continue
        if "/" in rel:
            # nested files are allowed but extension is validated from basename.
            filename=os.path.basename(rel)
        else:
            filename=rel
        if not _prog_allowed_filename(stage,filename,layout):
            errors.append(f"rejected {stage}/{rel}: file type does not match [{language}] programmer.prefs")
            continue
        target=os.path.abspath(os.path.join(_prog_paths(project)[stage],rel))
        root=os.path.abspath(_prog_paths(project)[stage])
        if os.path.commonpath([target,root])!=root:
            errors.append(f"rejected path outside project stage: {rel}")
            continue
        os.makedirs(os.path.dirname(target),exist_ok=True)
        try:
            Path(target).write_text(body.lstrip("\n").rstrip()+"\n",encoding="utf-8")
            written.append(os.path.relpath(target,CODE_DIR))
        except OSError as exc:
            errors.append(f"{stage}/{rel}: {exc}")
    if written:
        _prog_record_text_tokens(project,response_text,"generation_output","structured progfile generation")
    last_error="; ".join(errors)
    _prog_session_update(
        project,last_operation="generation",
        last_error=last_error,
        progress=(100 if written and not errors else 95 if written else 0),
        progress_label=("GENERATION COMPLETE" if written and not errors else "GENERATION PARTIAL" if written else "GENERATION FAILED")
    )
    _prog_gui_update(project,100 if written else 0,"GENERATION COMPLETE" if written else "GENERATION FAILED",error=last_error)
    return bool(written),written+errors


def _prog_generate_request(project,developer_request):
    project=_prog_safe_name(project)
    if not _prog_project_open(project):
        return False,f"Project {project} is not running. Use prog start {project} or prog resume {project}."
    request=str(developer_request or "").strip()
    if not request:
        return False,"Empty developer request."
    meta=_prog_read_metadata(project)
    language=meta.get("language","")
    _prog_session_update(project,last_operation="generation",last_error="",progress=5,progress_label="GENERATION START")
    _prog_gui_update(project,5,f"GENERATING {language.upper()}")
    full_prompt=_prog_generation_prompt(project,request)
    _prog_record_text_tokens(project,request,"developer_prompt","bound project generation request")
    try:
        _prog_gui_update(project,20,"QWEN GENERATING")
        reply=ping_qwen(full_prompt,explicit=True)
    except Exception as exc:
        msg=str(exc)
        _prog_session_update(project,last_error=msg,progress=0,progress_label="GENERATION ERROR")
        _prog_gui_update(project,0,"GENERATION ERROR",compiler_output=msg,error=msg)
        return False,msg
    _prog_gui_update(project,65,"QWEN RESPONSE RECEIVED",compiler_output=reply)
    # Always retain the latest model output as a candidate, even when structured
    # validation succeeds. A rejected candidate can later be committed with
    # `write` or revised with `rewrite <instructions>`.
    _prog_save_candidate(project,reply,request=request,status="pending",source="generation")
    ok,details=_prog_apply_generation(project,reply)
    if not ok:
        _prog_session_update(project,last_operation="generation candidate",last_error="structured write rejected; candidate retained",progress=100,progress_label="CANDIDATE READY")
        _prog_gui_update(project,100,"CANDIDATE READY",compiler_output=reply,error="Structured generation rejected; type write to commit candidate or rewrite <instructions>.")
        _prog_add_comment(project,"generation",f"Generation did not produce acceptable structured project files; candidate retained for write/rewrite. Request: {request}",snippet=reply[:12000],relation=f"project={project}; language={language}",feature="generation routing",status="candidate")
    return ok,{"reply":reply,"details":details}

def _prog_gui_update(project,progress,label,compiler_output="",error=""):
    """Publish project state through existing asciiart/textart GUI protocol."""
    project=_prog_safe_name(project)
    state=_prog_session_update(project,progress=int(progress),progress_label=str(label),last_error=(str(error) if error else _prog_session_load(project).get("last_error","")))
    meta=_prog_read_metadata(project)
    language=meta.get("language","")
    ledger=_prog_load_token_ledger(project)
    last_file=state.get("last_updated_file") or "(none)"
    last_time=state.get("last_updated_time") or "(none)"
    # Compiler/generation output temporarily owns the ASCII-art panel.
    if compiler_output:
        lines=str(compiler_output).splitlines()[-6:] or ["(no compiler output)"]
        write_art(*[f"[PROG] {line}" for line in lines])
    else:
        write_art(
            f"PROG {project} [{language}] {state.get('status','')}",
            f"{label} {int(progress)}%",
            f"Last: {last_file}",
            f"Time: {last_time}",
            f"Error: {(state.get('last_error') or 'none')[:120]}",
        )
    # Keep the ordinary views and add a dedicated project view.
    update_gui_stats(int(progress),str(label),f"PROG {project}: {state.get('status','')}")
    try:
        with open(TEXTART,"a",encoding="utf-8") as f:
            f.write(
                "[VIEW:project] PROGRAMMER PROJECT\n"
                f"Project: {project} | Language: {language} | Session: {state.get('status','')}\n"
                f"Source: {_prog_paths(project)['source']}\n"
                f"Configure: {_prog_paths(project)['configure']}\n"
                f"Build: {_prog_paths(project)['build']}\n"
                f"Program: {_prog_paths(project)['program']}\n"
                f"Comments: {_prog_paths(project)['comments']}\n"
                f"Last updated: {last_file} @ {last_time}\n"
                f"Last operation: {state.get('last_operation','none')}\n"
                f"Last error: {state.get('last_error') or 'none'}\n"
                f"Processed tokens: {ledger.get('processed_tokens',0)} | Value: {ledger.get('valuation',{}).get('token_attention_score',0)}\n"
                "[/VIEW]\n"
            )
    except OSError:
        pass

def _prog_comment_slug(filetype):
    """Normalize a referenced file/artifact type into a stable comments filename."""
    raw=str(filetype or "general").strip()
    if not raw:
        raw="general"
    # Keep a useful visual hint while avoiding path traversal and separators.
    clean=re.sub(r"[^A-Za-z0-9._+-]+","_",raw).strip("._")
    return clean[:64] or "general"

def _prog_comment_file(project,filetype):
    project=_prog_safe_name(project)
    return os.path.join(_prog_paths(project)["comments"],_prog_comment_slug(filetype)+".comments.txt")

def _prog_add_comment(project,filetype,comment,snippet="",relation="",feature="",status="note"):
    """
    Append durable project context. One file groups context by the artifact/file
    type it concerns (java, c, h, asm, jar, sh, etc.) and preserves enough detail
    to understand removed/restored features later.
    """
    project=_prog_safe_name(project)
    meta=_prog_read_metadata(project)
    if not meta:
        return False,f"No project metadata found for {project}."
    path=_prog_comment_file(project,filetype)
    os.makedirs(os.path.dirname(path),exist_ok=True)
    entry=[
        "=== AItech PROGRAMMER COMMENT ===",
        "timestamp: "+time.strftime("%Y-%m-%dT%H:%M:%S"),
        "project: "+project,
        "language: "+str(meta.get("language","unknown")),
        "regarding filetype: "+str(filetype or "general"),
        "status: "+str(status or "note"),
    ]
    if feature: entry.append("feature: "+str(feature))
    if relation: entry.append("relation: "+str(relation))
    entry.append("comment: "+str(comment or "").strip())
    if snippet:
        entry += ["snippet:", "```", str(snippet).rstrip(), "```"]
    entry += ["=== END COMMENT ===",""]
    try:
        with open(path,"a",encoding="utf-8") as f:
            f.write("\n".join(entry))
        return True,path
    except OSError as exc:
        return False,str(exc)

def _prog_read_comments(project,max_chars=12000):
    project=_prog_safe_name(project); cdir=_prog_paths(project)["comments"]
    if not os.path.isdir(cdir): return ""
    chunks=[]; used=0
    try: names=sorted(os.listdir(cdir))
    except OSError: return ""
    for name in names:
        path=os.path.join(cdir,name)
        if not os.path.isfile(path): continue
        try: body=Path(path).read_text(encoding="utf-8",errors="ignore")
        except OSError: continue
        if not body: continue
        remaining=max_chars-used
        if remaining<=0: break
        block=f"\n--- COMMENTS: {name} ---\n{body[:remaining]}"
        chunks.append(block); used+=len(block)
    return "".join(chunks)

def _prog_list_projects():
    names=set()
    for root in (CODE_SOURCE_DIR,CODE_CONFIGURE_DIR,CODE_BUILD_DIR,CODE_PROGRAM_DIR,CODE_COMMENTS_DIR):
        try: names.update(x for x in os.listdir(root) if os.path.isdir(os.path.join(root,x)))
        except OSError: pass
    return sorted(names)


def _prog_resolve_source_file(project,filename):
    project=_prog_safe_name(project)
    filename=str(filename or "").strip().strip("<>")
    if not filename:
        return None,None,"Filename is required."
    if os.path.isabs(filename) or ".." in Path(filename).parts:
        return None,None,"Unsafe filename/path."
    # Explicit stage-relative paths are allowed if they remain inside this project.
    source_root=os.path.abspath(_prog_paths(project)["source"])
    build_root=os.path.abspath(_prog_paths(project)["build"])
    candidates=[]
    if "/" in filename or "\\" in filename:
        rel=filename.replace("\\","/")
        for stage,root in (("source",source_root),("build",build_root)):
            target=os.path.abspath(os.path.join(root,rel))
            if os.path.commonpath([target,root])==root and os.path.isfile(target):
                candidates.append((stage,target))
    else:
        for stage,root in (("source",source_root),("build",build_root)):
            target=os.path.join(root,filename)
            if os.path.isfile(target):
                candidates.append((stage,target))
    if len(candidates)==1:
        return candidates[0][0],candidates[0][1],None
    if len(candidates)>1:
        return None,None,f"Filename {filename} exists in more than one editable stage; specify the stage-relative path."
    return None,None,f"Project file not found: {filename}"

def _prog_stage_names(filename):
    name=os.path.basename(str(filename or "").strip().strip("<>"))
    stem=os.path.splitext(name)[0] or name
    return name,stem

def _prog_compile_script_path(project,filename):
    _,stem=_prog_stage_names(filename)
    return os.path.join(_prog_paths(project)["configure"],f"{stem}.compile.sh")

def _prog_object_path(project,filename):
    _,stem=_prog_stage_names(filename)
    meta=_prog_read_metadata(project); lang=str(meta.get("language","")).lower()
    if lang=="java":
        return os.path.join(_prog_paths(project)["source"],stem+".class")
    return os.path.join(_prog_paths(project)["build"],stem+".o")

def _prog_binary_path(project,filename):
    _,stem=_prog_stage_names(filename)
    meta=_prog_read_metadata(project); lang=str(meta.get("language","")).lower()
    if lang=="java":
        return os.path.join(_prog_paths(project)["program"],stem+".jar")
    if lang=="bash":
        return os.path.join(_prog_paths(project)["program"],os.path.basename(filename))
    if lang=="python":
        return os.path.join(_prog_paths(project)["program"],os.path.basename(filename))
    return os.path.join(_prog_paths(project)["program"],stem)

def _prog_configure_file(project,filename):
    project=_prog_safe_name(project)
    if not _prog_project_open(project):
        return False,f"Project {project} is not running. Use prog resume {project}."
    stage,source,error=_prog_resolve_source_file(project,filename)
    if error: return False,error
    meta=_prog_read_metadata(project); lang=str(meta.get("language","")).lower()
    _,stem=_prog_stage_names(filename)
    obj=_prog_object_path(project,filename)
    script=_prog_compile_script_path(project,filename)
    os.makedirs(os.path.dirname(script),exist_ok=True)
    if lang=="asm":
        host_os=str(meta.get("host_os",sys.platform)).lower()
        host_arch=str(meta.get("host_arch","")).lower()
        if host_os=="darwin" and host_arch in ("arm64","aarch64"):
            command=f'clang -arch arm64 -c "{source}" -o "{obj}"'
        elif host_os=="darwin":
            command=f'nasm -f macho64 "{source}" -o "{obj}"'
        else:
            command=f'nasm -f elf64 "{source}" -o "{obj}"'
    elif lang=="c":
        command=f'cc -c "{source}" -o "{obj}"'
    elif lang=="java":
        # Preserve AItech's intentional Java layout: editable .java in build,
        # compiled .class in source.
        command=f'javac -d "{_prog_paths(project)["source"]}" "{source}"'
    elif lang in ("bash","python"):
        return False,f"{lang} is directly runnable and does not compile to an object file."
    else:
        return False,f"configure<{filename}> has no deterministic compiler rule for language [{lang}]. Add a language-specific compiler rule first."
    content=(
        "#!/usr/bin/env bash\nset -e\n"
        f"# AItech v0.1.42 compile stage | project={project} | language={lang} | input={os.path.basename(source)}\n"
        f'mkdir -p "{_prog_paths(project)["build"]}"\n'
        +command+"\n"
        +f'echo "{obj}"\n'
    )
    Path(script).write_text(content,encoding="utf-8")
    try: os.chmod(script,0o755)
    except OSError: pass
    _prog_session_update(project,last_operation=f"configure {filename}",last_error="",progress=100,progress_label="CONFIGURE COMPLETE")
    _prog_gui_update(project,100,"CONFIGURE COMPLETE",compiler_output=f"Generated compile script:\n{os.path.relpath(script,CODE_DIR)}\n{command}")
    return True,os.path.relpath(script,CODE_DIR)

def _prog_compile_file(project,filename):
    project=_prog_safe_name(project)
    script=_prog_compile_script_path(project,filename)
    if not os.path.isfile(script):
        return False,f"No compile script for {filename}. Run configure<{filename}> first."
    _prog_session_update(project,last_operation=f"compile {filename}",last_error="",progress=10,progress_label="COMPILE START")
    _prog_gui_update(project,10,"COMPILE START",compiler_output=f"$ {script}")
    try:
        _prog_gui_update(project,45,"COMPILING",compiler_output=f"Compiling {filename} -> build/{project}/")
        result=subprocess.run([script],cwd=os.path.dirname(script),stdout=subprocess.PIPE,stderr=subprocess.PIPE,text=True,timeout=1800)
        output=((result.stdout or "")+("\n"+result.stderr if result.stderr else "")).strip() or f"exit={result.returncode}"
        if result.returncode!=0:
            _prog_session_update(project,last_operation=f"compile {filename}",last_error=output,progress=100,progress_label="COMPILE FAILED")
            _prog_gui_update(project,100,"COMPILE FAILED",compiler_output=output,error=output)
            return False,output
        _prog_session_update(project,last_operation=f"compile {filename}",last_error="",progress=100,progress_label="COMPILE COMPLETE")
        _prog_gui_update(project,100,"COMPILE COMPLETE",compiler_output=output)
        return True,output
    except Exception as exc:
        msg=str(exc)
        _prog_session_update(project,last_operation=f"compile {filename}",last_error=msg,progress=0,progress_label="COMPILE ERROR")
        _prog_gui_update(project,0,"COMPILE ERROR",compiler_output=msg,error=msg)
        return False,msg

def _prog_build_file(project,filename):
    project=_prog_safe_name(project)
    if not _prog_project_open(project):
        return False,f"Project {project} is not running. Use prog resume {project}."
    meta=_prog_read_metadata(project); lang=str(meta.get("language","")).lower()
    obj=_prog_object_path(project,filename)
    binary=_prog_binary_path(project,filename)
    if lang=="java":
        # For Java, compile stage emits .class into source/ by AItech policy.
        class_dir=_prog_paths(project)["source"]
        classes=[x for x in os.listdir(class_dir) if x.endswith(".class")] if os.path.isdir(class_dir) else []
        if not classes: return False,f"No compiled .class files found. Run compile<{filename}> first."
        manifest=os.path.join(_prog_paths(project)["configure"],"MANIFEST.MF")
        main_class=os.path.splitext(os.path.basename(filename))[0]
        Path(manifest).write_text(f"Main-Class: {main_class}\n",encoding="utf-8")
        cmd=["jar","cfm",binary,manifest,"-C",class_dir,"."]
    else:
        if not os.path.isfile(obj):
            return False,f"Object file not found: {os.path.relpath(obj,CODE_DIR)}. Run compile<{filename}> first."
        if lang=="asm":
            host_os=str(meta.get("host_os",sys.platform)).lower()
            host_arch=str(meta.get("host_arch","")).lower()
            if host_os=="darwin":
                cmd=["clang"]+(["-arch","arm64"] if host_arch in ("arm64","aarch64") else [])+[obj,"-o",binary]
            else:
                cmd=["ld",obj,"-o",binary]
        elif lang=="c":
            cmd=["cc",obj,"-o",binary]
        else:
            return False,f"build<{filename}> has no deterministic linker rule for language [{lang}]."
    os.makedirs(os.path.dirname(binary),exist_ok=True)
    _prog_session_update(project,last_operation=f"build {filename}",last_error="",progress=15,progress_label="BUILD START")
    _prog_gui_update(project,15,"BUILD START",compiler_output="$ "+" ".join(cmd))
    try:
        result=subprocess.run(cmd,cwd=_prog_paths(project)["build"],stdout=subprocess.PIPE,stderr=subprocess.PIPE,text=True,timeout=1800)
        output=((result.stdout or "")+("\n"+result.stderr if result.stderr else "")).strip() or f"exit={result.returncode}"
        if result.returncode!=0:
            _prog_session_update(project,last_operation=f"build {filename}",last_error=output,progress=100,progress_label="BUILD FAILED")
            _prog_gui_update(project,100,"BUILD FAILED",compiler_output=output,error=output)
            return False,output
        if os.path.isfile(binary):
            try: os.chmod(binary,0o755)
            except OSError: pass
        _prog_session_update(project,last_operation=f"build {filename}",last_error="",progress=100,progress_label="BUILD COMPLETE")
        _prog_gui_update(project,100,"BUILD COMPLETE",compiler_output=f"{output}\n{os.path.relpath(binary,CODE_DIR)}")
        return True,os.path.relpath(binary,CODE_DIR)
    except Exception as exc:
        msg=str(exc)
        _prog_session_update(project,last_operation=f"build {filename}",last_error=msg,progress=0,progress_label="BUILD ERROR")
        _prog_gui_update(project,0,"BUILD ERROR",compiler_output=msg,error=msg)
        return False,msg

def _prog_terminal_command(binary,lang):
    if lang=="java" and str(binary).endswith(".jar"):
        return ["java","-jar",binary]
    if str(binary).endswith(".py"):
        return [sys.executable,binary]
    if str(binary).endswith(".sh"):
        return ["bash",binary]
    return [binary]

def _prog_test_file(project,filename):
    import shutil,shlex
    project=_prog_safe_name(project)
    binary=_prog_binary_path(project,filename)
    if not os.path.isfile(binary):
        return False,f"Built program not found: {os.path.relpath(binary,CODE_DIR)}. Run build<{filename}> first."
    lang=str(_prog_read_metadata(project).get("language","")).lower()
    cmd=_prog_terminal_command(binary,lang)
    quoted=" ".join(shlex.quote(x) for x in cmd) if "shlex" in globals() else " ".join(cmd)
    try:
        if sys.platform=="darwin":
            script=f'tell application "Terminal" to do script {json.dumps(quoted)}'
            subprocess.Popen(["osascript","-e",script],stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
        elif os.name=="nt":
            subprocess.Popen(["cmd","/c","start","cmd","/k"]+cmd)
        else:
            terminal=None
            for candidate in ("x-terminal-emulator","gnome-terminal","konsole","xterm"):
                if shutil.which(candidate):
                    terminal=candidate; break
            if not terminal:
                return False,"No supported terminal emulator found for test command."
            if terminal=="gnome-terminal":
                subprocess.Popen([terminal,"--","bash","-lc",quoted+"; echo; read -p 'Press Enter to close...'"])
            elif terminal=="konsole":
                subprocess.Popen([terminal,"-e","bash","-lc",quoted+"; echo; read -p 'Press Enter to close...'"])
            else:
                subprocess.Popen([terminal,"-e","bash","-lc",quoted+"; echo; read -p 'Press Enter to close...'"])
        _prog_session_update(project,last_operation=f"test {filename}",last_error="",progress=100,progress_label="TEST LAUNCHED")
        _prog_gui_update(project,100,"TEST LAUNCHED",compiler_output=f"New terminal: {quoted}")
        return True,quoted
    except Exception as exc:
        msg=str(exc)
        _prog_session_update(project,last_operation=f"test {filename}",last_error=msg,progress=0,progress_label="TEST ERROR")
        _prog_gui_update(project,0,"TEST ERROR",compiler_output=msg,error=msg)
        return False,msg

def _prog_list_code_folder(folder):
    raw=str(folder or "").strip().strip("<>").replace("\\","/")
    if not raw: raw="."
    if raw.startswith("/") or ".." in Path(raw).parts:
        return False,"list folder must stay inside AItech/code."
    target=os.path.abspath(os.path.join(CODE_DIR,raw))
    root=os.path.abspath(CODE_DIR)
    if os.path.commonpath([target,root])!=root:
        return False,"list folder must stay inside AItech/code."
    if not os.path.isdir(target):
        return False,f"Folder not found under code/: {raw}"
    rows=[]
    try:
        for name in sorted(os.listdir(target)):
            path=os.path.join(target,name)
            kind="dir" if os.path.isdir(path) else "file"
            try:
                stamp=time.strftime("%Y-%m-%d %H:%M:%S",time.localtime(os.path.getmtime(path)))
            except OSError:
                stamp="unknown"
            rows.append(f"{kind:4}  {name}  {stamp}")
    except OSError as exc:
        return False,str(exc)
    return True,(f"code/{raw.rstrip('/')}\n" if raw!="." else "code/\n")+("\n".join(rows) if rows else "(empty)")

def _prog_build(project):
    project=_prog_safe_name(project); script=os.path.join(_prog_paths(project)["configure"],"build.sh")
    if not _prog_project_open(project):
        return False,f"Project {project} is not running. Use prog start {project} or prog resume {project}."
    if not os.path.isfile(script):
        msg=f"No configure/build script exists for {project}."
        _prog_session_update(project,last_operation="build",last_error=msg,progress=0,progress_label="BUILD FAILED")
        _prog_gui_update(project,0,"BUILD FAILED",compiler_output=msg,error=msg)
        return False,msg
    _prog_session_update(project,last_operation="build",last_error="",progress=10,progress_label="BUILD START")
    _prog_gui_update(project,10,"BUILD START",compiler_output=f"$ {script}")
    try:
        _prog_gui_update(project,35,"COMPILING",compiler_output=f"Compiler/build script running:\n{script}")
        result=subprocess.run([script],cwd=os.path.dirname(script),stdout=subprocess.PIPE,stderr=subprocess.PIPE,text=True,timeout=1800)
        output=((result.stdout or "")+("\n"+result.stderr if result.stderr else "")).strip() or f"exit={result.returncode}"
        if result.returncode==0:
            _prog_session_update(project,last_operation="build",last_error="",progress=100,progress_label="BUILD COMPLETE")
            _prog_gui_update(project,100,"BUILD COMPLETE",compiler_output=output)
            return True,output
        msg=output
        _prog_session_update(project,last_operation="build",last_error=msg,progress=100,progress_label="BUILD FAILED")
        _prog_gui_update(project,100,"BUILD FAILED",compiler_output=output,error=msg)
        return False,msg
    except Exception as exc:
        msg=str(exc)
        _prog_session_update(project,last_operation="build",last_error=msg,progress=0,progress_label="BUILD ERROR")
        _prog_gui_update(project,0,"BUILD ERROR",compiler_output=msg,error=msg)
        return False,msg

def _prog_runnable(project):
    project=_prog_safe_name(project); meta=_prog_read_metadata(project); lang=meta.get("language","")
    pdir=_prog_paths(project)["program"]
    try: candidates=[os.path.join(pdir,x) for x in os.listdir(pdir) if x!="aitech_project.json"]
    except OSError: return None
    if lang=="java":
        jars=[x for x in candidates if x.lower().endswith(".jar")]
        return jars[0] if jars else None
    preferred=[x for x in candidates if os.path.isfile(x) and (os.access(x,os.X_OK) or x.endswith((".sh",".py",".bat",".cmd")))]
    return preferred[0] if preferred else (candidates[0] if candidates else None)

def _prog_run(project):
    project=_prog_safe_name(project)
    if not _prog_project_open(project):
        return False,f"Project {project} is not running. Use prog start {project} or prog resume {project}."
    path=_prog_runnable(project)
    if not path:
        msg="No runnable program artifact found."
        _prog_session_update(project,last_operation="run",last_error=msg,progress=0,progress_label="RUN FAILED")
        _prog_gui_update(project,0,"RUN FAILED",compiler_output=msg,error=msg)
        return False,msg
    lang=_prog_read_metadata(project).get("language","")
    try:
        if lang=="java" and path.endswith(".jar"): cmd=["java","-jar",path]
        elif path.endswith(".py"): cmd=[sys.executable,path]
        elif path.endswith(".sh"): cmd=["bash",path]
        else: cmd=[path]
        _prog_session_update(project,last_operation="run",last_error="",progress=20,progress_label="RUNNING")
        _prog_gui_update(project,20,"RUNNING",compiler_output="$ "+" ".join(cmd))
        result=subprocess.run(cmd,cwd=os.path.dirname(path),stdout=subprocess.PIPE,stderr=subprocess.PIPE,text=True,timeout=1800)
        output=((result.stdout or "")+("\n"+result.stderr if result.stderr else "")).strip() or f"exit={result.returncode}"
        if result.returncode==0:
            _prog_session_update(project,last_operation="run",last_error="",progress=100,progress_label="RUN COMPLETE")
            _prog_gui_update(project,100,"RUN COMPLETE",compiler_output=output)
            return True,output
        _prog_session_update(project,last_operation="run",last_error=output,progress=100,progress_label="RUN FAILED")
        _prog_gui_update(project,100,"RUN FAILED",compiler_output=output,error=output)
        return False,output
    except Exception as exc:
        msg=str(exc)
        _prog_session_update(project,last_operation="run",last_error=msg,progress=0,progress_label="RUN ERROR")
        _prog_gui_update(project,0,"RUN ERROR",compiler_output=msg,error=msg)
        return False,msg

def get_programmer_context_reference():
    projects=_prog_list_projects()
    prefs=_read_programmer_prefs()
    lines=[
        "[AItech PROGRAMMER/PROG workspace]",
        f"mode={'ON' if programmer_mode_enabled else 'OFF'}",
        f"developer_flow={'PAUSED' if developer_flow_paused else 'RUNNING'}",
        f"root={CODE_DIR}",
        f"language_registry={PROGRAMMER_PREFS}",
        "stages=source -> configure -> build -> program + comments(context memory)",
        "Each project owns the same project-named folder under all five folders: source, configure, build, program, and comments.",
        "ASM/C: source files in source; configuration/linker scripts in configure; object/intermediate files in build; runnable binary in program.",
        "Bash/Python: directly runnable scripts belong in program; dependencies/configuration belong in configure.",
        "Java intentional AItech layout: .java in build; .class in source; prerequisites/build instructions in configure; final .jar in program.",
        "Do not normalize the Java layout to conventional directory naming.",
        "comments/<project> is durable project context memory grouped by referenced file/artifact type; it stores snippets, rationale, relationships, removed-feature history, and restoration clues.",
        "When reconstructing or restoring a project feature, consult the active project comments before inventing the old implementation; comments preserve project-specific historical intent.",
    ]
    lines.append(f"programmer_prefs={PROGRAMMER_PREFS}")
    for language,layout in prefs.items():
        lines.append(
            f"prefs[{language}]: source=[{', '.join(layout.get('source',[]))}] "
            f"configure=[{', '.join(layout.get('configure',[]))}] "
            f"build=[{', '.join(layout.get('build',[]))}] "
            f"program=[{', '.join(layout.get('program',[]))}] "
            f"comments=[{', '.join(layout.get('comments',[]))}] "
            f"qwen prompt={layout.get('qwen prompt','')} "
            f"active projects={{{', '.join(layout.get('active projects',[]))}}}"
        )
    comment_budget=12000
    included=set()
    if active_programmer_project:
        lines.append("active_project="+str(active_programmer_project))
        ledger=_prog_load_token_ledger(active_programmer_project)
        lines.append(
            f"active_project_tokens={ledger.get('processed_tokens',0)} "
            f"token_events={ledger.get('events',0)} "
            f"project_valuation={ledger.get('valuation',{})}"
        )
        comment_context=_prog_read_comments(active_programmer_project,min(8000,comment_budget))
        if comment_context:
            lines.append("[active project comments: "+str(active_programmer_project)+"]"+comment_context)
            comment_budget-=min(len(comment_context),comment_budget)
            included.add(str(active_programmer_project))
    # Also expose bounded comments for projects explicitly marked active in programmer.prefs.
    for language,layout in prefs.items():
        for project in layout.get("active projects",[]):
            if comment_budget<=0: break
            project=_prog_safe_name(project)
            if project in included: continue
            comment_context=_prog_read_comments(project,min(4000,comment_budget))
            ledger=_prog_load_token_ledger(project)
            lines.append(
                f"registered_active_project_metrics[{language}/{project}]: "
                f"processed_tokens={ledger.get('processed_tokens',0)} valuation={ledger.get('valuation',{})}"
            )
            if comment_context:
                lines.append(f"[registered active project comments: {language}/{project}]"+comment_context)
                comment_budget-=min(len(comment_context),comment_budget)
                included.add(project)
        if comment_budget<=0: break
    if projects: lines.append("projects="+",".join(projects[:50]))
    return "\n".join(lines)

def _persist_standard_mode(enabled):
    value="1" if enabled else "0"
    try:
        body=Path(PROMPTS_TXT).read_text(encoding="utf-8", errors="ignore")
        if re.search(r"(?m)^STANDARD_MODE_ENABLED\s*=", body): body=re.sub(r"(?m)^STANDARD_MODE_ENABLED\s*=.*$", f"STANDARD_MODE_ENABLED = {value}", body, count=1)
        else: body=body.replace("[/config]", f"STANDARD_MODE_ENABLED = {value}\n[/config]", 1)
        Path(PROMPTS_TXT).write_text(body, encoding="utf-8"); PROMPT_CONFIG["STANDARD_MODE_ENABLED"]=value
    except OSError as exc: update_gui_chat("SYS", f"stan persistence failed: {exc}")


def _standard_program_key(name):
    return re.sub(r"[^a-z0-9]+", "", str(name or "").lower())

def _standard_required_programs():
    ordered=[STANDARD_IMAGE_PROGRAM_CFG,STANDARD_VIDEO_PROGRAM_CFG,STANDARD_AUDIO_PROGRAM_CFG,STANDARD_STT_PROGRAM_CFG,STANDARD_TTS_PROGRAM_CFG,STANDARD_MEDIA_PROGRAM_CFG]
    out=[]; seen=set()
    for name in ordered:
        name=str(name or "").strip(); key=_standard_program_key(name)
        if name and key and key not in seen: seen.add(key); out.append(name)
    return out

def _standard_installer_path():
    return os.path.join(DGAPI_DIR,"src","installer.sh")

def _run_standard_installer(*args):
    path=_standard_installer_path()
    if not os.path.isfile(path):
        return subprocess.CompletedProcess([path,*args],127,"","installer.sh is missing")
    try:
        return subprocess.run([path,*args],stdout=subprocess.PIPE,stderr=subprocess.PIPE,text=True,timeout=3600)
    except Exception as exc:
        return subprocess.CompletedProcess([path,*args],126,"",str(exc))

def _read_standard_dependency_states(programs):
    if not programs: return {}
    result=_run_standard_installer("--check",*programs); states={}
    for raw in str(result.stdout or "").splitlines():
        parts=raw.split("|",3)
        if len(parts)>=2:
            states[_standard_program_key(parts[0])]={"program":parts[0],"state":parts[1],"arguments":parts[2] if len(parts)>2 else "","detect":parts[3] if len(parts)>3 else ""}
    for name in programs:
        states.setdefault(_standard_program_key(name),{"program":name,"state":"unregistered","arguments":"","detect":""})
    return states

standard_disabled_programs=set()

def _stan_dependency_health(offer_install=True):
    global standard_disabled_programs
    programs=_standard_required_programs(); installer=_standard_installer_path()
    if not os.path.isfile(installer):
        standard_disabled_programs={_standard_program_key(x) for x in programs}
        print(f"[STANDARD/STAN] installer missing: {installer}")
        return False

    # A repeated `stan` intentionally clears previous error;<code> diagnostics
    # before a fresh scan. Failed retries will write a new error code.
    _run_standard_installer("--clear-errors")
    scan=_run_standard_installer("--scan")
    if scan.stdout:
        for line in scan.stdout.splitlines():
            if line.strip(): print(f"[installer scan] {line}")

    states=_read_standard_dependency_states(programs)
    missing=[v["program"] for v in states.values() if v["state"]!="t"]

    if missing and offer_install:
        print("[STANDARD/STAN] Missing configured programs: "+", ".join(missing))
        sys.stdout.write(TERM_USER_LIGHT_BROWN+"Auto-run installer for these STAN dependencies? (y/n): ")
        sys.stdout.flush()
        try: answer=input("").strip().lower()
        except (EOFError,KeyboardInterrupt): answer="n"
        finally: sys.stdout.write(TERM_RESET); sys.stdout.flush()

        if answer in ("y","yes"):
            result=_run_standard_installer("--ensure",*missing)
            if result.stdout: print(result.stdout.rstrip())
            if result.stderr: print(result.stderr.rstrip())
            _run_standard_installer("--scan")
            states=_read_standard_dependency_states(programs)
        else:
            print("[STANDARD/STAN] Installation declined; missing adapters remain disabled.")

    standard_disabled_programs={key for key,info in states.items() if info.get("state")!="t"}
    if standard_disabled_programs:
        names=[info["program"] for key,info in states.items() if key in standard_disabled_programs]
        print("[STANDARD/STAN] Disabled unavailable adapters: "+", ".join(names))
    else:
        print("[STANDARD/STAN] All configured external programs detected.")
    return not standard_disabled_programs

def _stan_program_available(name):
    return _standard_program_key(name) not in standard_disabled_programs

def _standard_output_directory():
    configured=str(STANDARD_OUTPUT_DIR_CFG or "session.noq/standard_outputs").strip(); path=configured if os.path.isabs(configured) else os.path.join(BASE_DIR, configured); os.makedirs(path, exist_ok=True); return path

def _run_standard_generator(modality, prompt):
    modality=str(modality or "").lower().strip(); prompt=str(prompt or "").strip()
    table={"image":(STANDARD_IMAGE_PROGRAM_CFG,STANDARD_IMAGE_COMMAND_CFG,STANDARD_IMAGE_MODEL_CFG,STANDARD_IMAGE_EXTENSION_CFG),"video":(STANDARD_VIDEO_PROGRAM_CFG,STANDARD_VIDEO_COMMAND_CFG,STANDARD_VIDEO_MODEL_CFG,STANDARD_VIDEO_EXTENSION_CFG),"audio":(STANDARD_AUDIO_PROGRAM_CFG,STANDARD_AUDIO_COMMAND_CFG,STANDARD_AUDIO_MODEL_CFG,STANDARD_AUDIO_EXTENSION_CFG)}
    if modality not in table or not prompt: return None
    program,command,model_path,extension=table[modality]
    if not _stan_program_available(program):
        update_gui_chat("SYS", f"stan {modality}: {program} disabled because installation was not confirmed")
        return None
    if not command: update_gui_chat("SYS", f"stan {modality}: {program} selected but command is blank"); return None
    ext=str(extension or {"image":".png","video":".mp4","audio":".wav"}[modality]).strip(); ext=ext if ext.startswith(".") else "."+ext; ext=re.sub(r"[^A-Za-z0-9._-]","",ext)
    out_path=os.path.join(_standard_output_directory(), f"{modality}_{int(time.time()*1000)}{ext}")
    run_cmd=str(command).replace("{output}", shlex.quote(out_path)).replace("{model}", shlex.quote(str(model_path or "")))
    try:
        result=subprocess.run(run_cmd,input=prompt.encode("utf-8"),stdout=subprocess.PIPE,stderr=subprocess.PIPE,shell=True,timeout=1800)
        if os.path.exists(out_path) and os.path.getsize(out_path)>0: return out_path
        raw=bytes(result.stdout or b""); decoded=raw.decode("utf-8",errors="ignore").strip()
        if decoded and os.path.exists(decoded): return os.path.abspath(decoded)
        if raw and result.returncode==0:
            Path(out_path).write_bytes(raw)
            if os.path.getsize(out_path)>0: return out_path
        update_gui_chat("SYS", f"stan {modality}: {program} returned no usable file (rc={result.returncode})")
    except Exception as exc: update_gui_chat("SYS", f"stan {modality} failed via {program}: {exc}")
    return None

def _detect_generation_request(text):
    low=str(text or "").lower()
    if not re.search(r"\b(generate|create|make|render|synthesize|produce)\b",low): return None
    if re.search(r"\b(image|picture|photo|artwork|illustration)\b",low): return "image"
    if re.search(r"\b(video|movie|animation|clip)\b",low): return "video"
    if re.search(r"\b(audio|sound|music|song|soundscape)\b",low): return "audio"
    return None

def maybe_route_media_generation(text):
    modality=_detect_generation_request(text)
    if not modality: return None
    if standard_mode_enabled:
        path=_run_standard_generator(modality,text)
        if path: return path
    if modality=="image":
        command=VISION_TEXT_TO_IMAGE_TCP_CMD_CFG or VISION_TEXT_TO_IMAGE_UDP_CMD_CFG
        payload=_run_text_to_image(command,text,channel="native image request") if command else b""
        if payload:
            out_path=os.path.join(_standard_output_directory(),f"image_native_{int(time.time()*1000)}.png")
            try: Path(out_path).write_bytes(payload); return out_path
            except OSError: return None
    return None

def _run_text_to_image(command, text, channel="vision output"):
    """Run an experimental model-text -> image-bytes translator."""
    cmd = str(command or "").strip()
    prompt = str(text or "").strip()
    if not cmd or not prompt:
        return b""
    output_path = None
    try:
        run_cmd = cmd
        if "{output}" in run_cmd:
            fd, output_path = tempfile.mkstemp(prefix="aitech_vision_out_", suffix=".png")
            os.close(fd)
            try: os.unlink(output_path)
            except OSError: pass
            run_cmd = run_cmd.replace("{output}", shlex.quote(output_path))
        result = subprocess.run(
            run_cmd, input=prompt.encode("utf-8"), stdout=subprocess.PIPE,
            stderr=subprocess.PIPE, shell=True, timeout=600,
        )
        if output_path and os.path.exists(output_path):
            with open(output_path, "rb") as f:
                return f.read()
        return bytes(result.stdout or b"")
    except Exception as exc:
        update_gui_chat("SYS", f"{channel} generation failed: {exc}")
        return b""
    finally:
        if output_path:
            try: os.unlink(output_path)
            except OSError: pass


def publish_vision_output(text, source="model"):
    """Regenerate optional TCP/UDP image output only while its daemon is UP."""
    clean = str(text or "").strip()
    if not clean:
        return
    daemon = globals().get("vision_output_daemon")
    if daemon is None or not daemon.is_alive():
        return
    tcp_img = _run_text_to_image(VISION_TEXT_TO_IMAGE_TCP_CMD_CFG, clean, "Vision TCP output")
    udp_img = _run_text_to_image(VISION_TEXT_TO_IMAGE_UDP_CMD_CFG, clean, "Vision UDP output")
    with VISION_OUTPUT_LOCK:
        VISION_OUTPUT_STATE["sequence"] += 1
        VISION_OUTPUT_STATE["text"] = clean
        VISION_OUTPUT_STATE["source"] = str(source)
        VISION_OUTPUT_STATE["timestamp"] = time.time()
        if tcp_img:
            VISION_OUTPUT_STATE["tcp_image"] = tcp_img
        if udp_img:
            VISION_OUTPUT_STATE["udp_image"] = udp_img


def _vision_infer_description(description, channel):
    """Feed an externally produced visual description directly to the model."""
    global session_history
    clean = str(description or "").strip()
    if not clean or tokenizer is None or model is None:
        return ""
    sensory_prompt = f"Visual sensory input ({channel}): {clean}"
    inputs = tokenizer(f"User: {sensory_prompt}\nAssistant:", return_tensors="pt").to(device)
    model.eval()
    with torch.no_grad():
        outputs = model.generate(
            **inputs, max_new_tokens=min(150, TRAINING_GENERATION_MAX_CFG),
            pad_token_id=tokenizer.eos_token_id, do_sample=True, temperature=0.75,
        )
    response = tokenizer.decode(
        outputs[0][inputs["input_ids"].shape[1]:], skip_special_tokens=True
    ).strip()
    if response:
        stamp = time.strftime("%Y-%m-%dT%H:%M:%S")
        interaction_log = f"\n[{stamp}] User ({channel}): {clean}\nAssistant: {response}\n"
        session_history += interaction_log
        mark_wake_consolidation_if_needed()
        append_memory_file(
            CHAT_LOG, interaction_log, what="experimental visual interaction",
            why="journal.txt owns chronological sensory interactions",
        )
        update_gui_chat("VISION-IN", clean)
        update_gui_chat("VISION-OUT", response)
        publish_headset_output(response, source=channel)
        publish_vision_output(response, source=channel)
    return response


class VisionInputDaemon(threading.Thread):
    """Dual experimental image input: left TCP + right UDP on configurable port 6666."""
    def __init__(self, tcp_host, tcp_port, udp_host, udp_port):
        super().__init__(daemon=True)
        self.tcp_host, self.tcp_port = tcp_host, tcp_port
        self.udp_host, self.udp_port = udp_host, udp_port
        self.stop_event = threading.Event()
        self.tcp_socket = None
        self.udp_socket = None

    def stop(self):
        self.stop_event.set()
        for sock in (self.tcp_socket, self.udp_socket):
            try:
                if sock: sock.close()
            except Exception: pass

    def _handle_tcp(self, client):
        try:
            chunks=[]
            while True:
                piece=client.recv(65536)
                if not piece: break
                chunks.append(piece)
            description = _run_binary_to_text(
                VISION_IMAGE_TO_TEXT_LEFT_CMD_CFG, b"".join(chunks),
                channel="Left Image", suffix=".image",
            )
            response = _vision_infer_description(description, "Left Image TCP") if description else ""
            if response: client.sendall(response.encode("utf-8"))
        except Exception: pass
        finally:
            try: client.close()
            except Exception: pass

    def run(self):
        try:
            self.tcp_socket = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
            self.tcp_socket.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
            self.tcp_socket.bind((self.tcp_host, self.tcp_port))
            self.tcp_socket.listen(4); self.tcp_socket.setblocking(False)
            self.udp_socket = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
            self.udp_socket.bind((self.udp_host, self.udp_port)); self.udp_socket.setblocking(False)
            update_gui_chat("SYS", f"EXPERIMENTAL vision inputs UP: TCP {self.tcp_host}:{self.tcp_port} | UDP {self.udp_host}:{self.udp_port}")
            while not self.stop_event.is_set():
                try: ready,_,_=select.select([self.tcp_socket,self.udp_socket],[],[],0.5)
                except (OSError, ValueError): break
                for sock in ready:
                    if sock is self.tcp_socket:
                        try:
                            client,_=self.tcp_socket.accept()
                            threading.Thread(target=self._handle_tcp,args=(client,),daemon=True).start()
                        except OSError: pass
                    else:
                        try:
                            raw,_=self.udp_socket.recvfrom(65507)
                            desc=_run_binary_to_text(VISION_IMAGE_TO_TEXT_RIGHT_CMD_CFG,raw,channel="Right Image",suffix=".image")
                            if desc:
                                threading.Thread(target=_vision_infer_description,args=(desc,"Right Image UDP"),daemon=True).start()
                        except OSError: pass
        except Exception as exc:
            update_gui_chat("SYS", f"EXPERIMENTAL vision input daemon failed: {exc}")
        finally: self.stop()


class VisionOutputDaemon(threading.Thread):
    """Experimental TCP/UDP image output server on configurable port 5555."""
    def __init__(self, tcp_host, tcp_port, udp_host, udp_port):
        super().__init__(daemon=True)
        self.tcp_host,self.tcp_port=tcp_host,tcp_port
        self.udp_host,self.udp_port=udp_host,udp_port
        self.stop_event=threading.Event(); self.tcp_socket=None; self.udp_socket=None

    def stop(self):
        self.stop_event.set()
        for sock in (self.tcp_socket,self.udp_socket):
            try:
                if sock: sock.close()
            except Exception: pass

    def _serve_tcp(self, client):
        try:
            with VISION_OUTPUT_LOCK: payload=bytes(VISION_OUTPUT_STATE.get("tcp_image",b""))
            # 8-byte ASCII hex length header followed by image bytes.
            client.sendall(f"{len(payload):08x}".encode("ascii")+payload)
        except Exception: pass
        finally:
            try: client.close()
            except Exception: pass

    def run(self):
        try:
            self.tcp_socket=socket.socket(socket.AF_INET,socket.SOCK_STREAM)
            self.tcp_socket.setsockopt(socket.SOL_SOCKET,socket.SO_REUSEADDR,1)
            self.tcp_socket.bind((self.tcp_host,self.tcp_port)); self.tcp_socket.listen(4); self.tcp_socket.setblocking(False)
            self.udp_socket=socket.socket(socket.AF_INET,socket.SOCK_DGRAM)
            self.udp_socket.bind((self.udp_host,self.udp_port)); self.udp_socket.setblocking(False)
            update_gui_chat("SYS",f"EXPERIMENTAL image outputs UP: TCP {self.tcp_host}:{self.tcp_port} | UDP {self.udp_host}:{self.udp_port}")
            while not self.stop_event.is_set():
                try: ready,_,_=select.select([self.tcp_socket,self.udp_socket],[],[],0.5)
                except (OSError,ValueError): break
                for sock in ready:
                    if sock is self.tcp_socket:
                        try:
                            client,_=self.tcp_socket.accept()
                            threading.Thread(target=self._serve_tcp,args=(client,),daemon=True).start()
                        except OSError: pass
                    else:
                        try:
                            _,addr=self.udp_socket.recvfrom(1024)
                            with VISION_OUTPUT_LOCK: payload=bytes(VISION_OUTPUT_STATE.get("udp_image",b""))
                            # UDP cannot reliably carry arbitrarily large images. Send a compact
                            # status marker when external conversion exceeds one safe datagram.
                            if len(payload) <= 60000:
                                self.udp_socket.sendto(payload,addr)
                            else:
                                self.udp_socket.sendto(b"AITECH_IMAGE_TOO_LARGE_USE_TCP",addr)
                        except OSError: pass
        except Exception as exc:
            update_gui_chat("SYS",f"EXPERIMENTAL vision output daemon failed: {exc}")
        finally: self.stop()


class VideoTranscriptionHandler(BaseHTTPRequestHandler):
    def do_OPTIONS(self):
        self.send_response(200); self.send_header("Access-Control-Allow-Origin","*")
        self.send_header("Access-Control-Allow-Methods","POST, OPTIONS")
        self.send_header("Access-Control-Allow-Headers","Content-Type"); self.end_headers()

    def do_POST(self):
        if self.path not in ("/", "/transcribe", "/api/v1/transcribe"):
            self.send_response(404); self.end_headers(); return
        try:
            length=int(self.headers.get("Content-Length","0")); raw=self.rfile.read(length)
            transcript=_run_binary_to_text(VISION_VIDEO_TO_TEXT_HTTP_CMD_CFG,raw,channel="Video HTTP",suffix=".video")
            response=_vision_infer_description(transcript,"Video HTTP") if transcript else ""
            body=json.dumps({"experimental":True,"transcript":transcript,"response":response},ensure_ascii=False).encode("utf-8")
            self.send_response(200); self.send_header("Content-Type","application/json; charset=utf-8")
            self.send_header("Access-Control-Allow-Origin","*"); self.send_header("Content-Length",str(len(body)))
            self.end_headers(); self.wfile.write(body)
        except Exception as exc:
            body=json.dumps({"experimental":True,"error":str(exc)}).encode("utf-8")
            self.send_response(500); self.send_header("Content-Type","application/json")
            self.send_header("Content-Length",str(len(body))); self.end_headers(); self.wfile.write(body)
    def log_message(self, format, *args): pass


class VideoTranscriptionDaemon(threading.Thread):
    def __init__(self,host,port):
        super().__init__(daemon=True); self.host,self.port=host,port; self.server=None
    def stop(self):
        if self.server:
            try: self.server.shutdown()
            except Exception: pass
            try: self.server.server_close()
            except Exception: pass
    def run(self):
        try:
            self.server=HTTPServer((self.host,self.port),VideoTranscriptionHandler)
            update_gui_chat("SYS",f"EXPERIMENTAL video transcription UP: HTTP {self.host}:{self.port}/transcribe")
            self.server.serve_forever(poll_interval=0.5)
        except Exception as exc:
            update_gui_chat("SYS",f"EXPERIMENTAL video daemon failed: {exc}")
        finally:
            try:
                if self.server: self.server.server_close()
            except Exception: pass


# ── PINNED TERMINAL / RESPONSIVE PROCESS DASHBOARD ──────────────────────────
# The runtime keeps one fixed status row, a responsive Current Thought snapshot,
# a chronological scrolling process-history viewport, and a fixed input row.
# Background workers still write ordinary text; the writer classifies that text
# for the dashboard without changing the processing path that produced it.
AUTOKERNEL_DASHBOARD_ENABLED = False
AUTOKERNEL_DASHBOARD_CURRENT = {
    "PONDER": "", "WAKE": "", "THEORY": "", "QWEN": "",
    "BRAIN": "", "TRAINING": "", "CE THOUGHT": "", "AMDREAM": "",
    "USER": "", "MOUTH": "",
}
AUTOKERNEL_DASHBOARD_HISTORY = deque(maxlen=1000)
AUTOKERNEL_DASHBOARD_HOTSPOTS = {}
AUTOKERNEL_DASHBOARD_RENDER = None
AUTOKERNEL_DASHBOARD_LAST_SIZE = (0, 0)
AUTOKERNEL_DASHBOARD_VIEWING = False


def _term_size():
    size = shutil.get_terminal_size((100, 36))
    return max(40, size.columns), max(18, size.lines)


def _dashboard_layout():
    cols, rows = _term_size()
    # Character cells are taller than they are wide, so a visually pleasant
    # thought dashboard uses roughly one row per 9-11 columns, then clamps to
    # leave useful history and input space on short terminals.
    thought_content = max(8, min(16, int(round(cols / 10.0))))
    fixed_tail = 8                 # USER/MOUTH + history title + input title/input
    max_thought = max(6, rows - fixed_tail - 6)
    thought_content = min(thought_content, max_thought)
    status_row = 1
    thought_title = 2
    thought_top = 3
    thought_bottom = thought_top + thought_content - 1
    exchange_top = thought_bottom + 1
    exchange_height = 6 if rows >= 30 else 4
    exchange_bottom = exchange_top + exchange_height - 1
    history_title = exchange_bottom + 1
    input_title = max(history_title + 2, rows - 1)
    input_row = rows
    history_top = history_title + 1
    history_bottom = max(history_top, input_title - 1)
    return {
        "cols": cols, "rows": rows,
        "status_row": status_row,
        "thought_title": thought_title,
        "thought_top": thought_top,
        "thought_bottom": thought_bottom,
        "exchange_top": exchange_top,
        "exchange_bottom": exchange_bottom,
        "history_title": history_title,
        "history_top": history_top,
        "history_bottom": history_bottom,
        "input_title": input_title,
        "input_row": input_row,
    }


def _scroll_top():
    return _dashboard_layout()["history_top"] if AUTOKERNEL_DASHBOARD_ENABLED else 2


def _scroll_bot():
    if AUTOKERNEL_DASHBOARD_ENABLED:
        return _dashboard_layout()["history_bottom"]
    _, rows = _term_size()
    return max(3, rows - 1)


def _set_scroll_region():
    sys.stdout.write(f"\033[{_scroll_top()};{_scroll_bot()}r")


def _draw_prompt_pin(partial=""):
    layout = _dashboard_layout() if AUTOKERNEL_DASHBOARD_ENABLED else None
    _, rows = _term_size()
    row = layout["input_row"] if layout else rows
    sys.stdout.write(
        f"\033[s\033[{row};1H\033[K"
        "\033[1;32m[Terminal] > \033[0m"
        f"{partial}\033[u"
    )
    sys.stdout.flush()


def _move_to_scroll():
    sys.stdout.write(f"\033[{_scroll_bot()};1H")
    sys.stdout.flush()


def _dashboard_plain(text):
    # Dashboard snapshots should not inherit nested ANSI color/control strings.
    return re.sub(r"\x1b\[[0-9;?<>]*[ -/]*[@-~]", "", str(text)).replace("\r", "").strip()


def _dashboard_classify_line(line):
    plain = _dashboard_plain(line)
    low = plain.lower()
    if not plain:
        return None
    if plain.startswith("Mouth:"):
        return "MOUTH"
    if "brain (internal draft)" in low:
        return "BRAIN"
    if "[live training]" in low or "synapses updated" in low:
        return "TRAINING"
    if low.startswith("[amdream]") or low.startswith("[hyper-dream]") or "reorganizing" in low and "amdream" in low:
        return "AMDREAM"
    if "theory engine" in low or low.startswith("[theory]"):
        return "THEORY"
    if "qwen" in low and any(tag in low for tag in ("[qwen", "qwen]", "gguf(qwen)", "qwen->", "->qwen")):
        return "QWEN"
    if "ponder" in low or "interest:" in low:
        return "PONDER"
    if "wake" in low and any(x in low for x in ("[wake", "wake mode", "wake:qwen")):
        return "WAKE"
    if "ce thought" in low:
        return "CE THOUGHT"
    return None


def _dashboard_publish(label, text, add_history=True):
    label = str(label or "").upper()
    clean = _dashboard_plain(text)
    if label in AUTOKERNEL_DASHBOARD_CURRENT and clean:
        AUTOKERNEL_DASHBOARD_CURRENT[label] = clean
    if add_history and clean:
        stamp = time.strftime("%H:%M:%S")
        AUTOKERNEL_DASHBOARD_HISTORY.append((stamp, label or "PROCESS", clean))
    renderer = AUTOKERNEL_DASHBOARD_RENDER
    if AUTOKERNEL_DASHBOARD_ENABLED and callable(renderer) and not AUTOKERNEL_DASHBOARD_VIEWING:
        try:
            renderer(snapshot_only=True)
        except Exception:
            pass


def _dashboard_capture_text(text):
    # A single write can contain several logical lines. Preserve chronological
    # history as written and update only recognized current-thought panels.
    for raw in str(text).splitlines():
        clean = _dashboard_plain(raw)
        if not clean:
            continue
        label = _dashboard_classify_line(clean)
        if label:
            current_value = clean
            if label == "MOUTH" and clean.startswith("Mouth:"):
                current_value = clean.split(":", 1)[1].strip()
            AUTOKERNEL_DASHBOARD_CURRENT[label] = current_value
        AUTOKERNEL_DASHBOARD_HISTORY.append((time.strftime("%H:%M:%S"), label or "PROCESS", clean))


class _ScrollRegionWriter:
    """Write asynchronous output only inside the dashboard history viewport."""
    def __init__(self, underlying):
        self._u = underlying

    def write(self, text):
        if not text:
            return 0
        if AUTOKERNEL_DASHBOARD_ENABLED:
            _dashboard_capture_text(text)
        sb = _scroll_bot()
        rendered = f"\033[s\033[{sb};1H" + text + "\033[u"
        result = self._u.write(rendered)
        if AUTOKERNEL_DASHBOARD_ENABLED and callable(AUTOKERNEL_DASHBOARD_RENDER) and not AUTOKERNEL_DASHBOARD_VIEWING:
            try:
                AUTOKERNEL_DASHBOARD_RENDER(snapshot_only=True)
            except Exception:
                pass
        return len(text) if result is None else result

    def flush(self): self._u.flush()
    def fileno(self): return self._u.fileno()
    def isatty(self): return getattr(self._u, "isatty", lambda: False)()
    @property
    def encoding(self): return getattr(self._u, "encoding", "utf-8")
    @property
    def errors(self): return getattr(self._u, "errors", "replace")
    @property
    def softspace(self): return getattr(self._u, "softspace", 0)

# ── TERMINAL SPEAKER COLOR SEMANTICS (v28) ─────────────────────────────────
# These colors apply only to terminal presentation. Stored memories, training
# text, network payloads, and model outputs remain raw/uncolored.
TERM_RESET = "\033[0m"
TERM_USER_LIGHT_BROWN = "\033[38;5;180m"
TERM_SENSORY_LIGHT_YELLOW = "\033[93m"
TERM_AUTONOMOUS_DARK_TEAL = "\033[38;5;30m"

def terminal_user(text):
    return f"{TERM_USER_LIGHT_BROWN}{text}{TERM_RESET}"

def terminal_sensory(text):
    return f"{TERM_SENSORY_LIGHT_YELLOW}{text}{TERM_RESET}"

def terminal_autonomous(text):
    return f"{TERM_AUTONOMOUS_DARK_TEAL}{text}{TERM_RESET}"

def colorize_cognition(text):
    """Gray structural/schema noise while leaving ordinary answer text prominent."""
    gray = "\033[90m"
    reset = "\033[0m"
    noise_pattern = (
        r'(\[.*?\]|<.*?>|^#.*|\b\d{4}-\d{2}-\d{2}(?:T\S+)?\b|'
        r'\S+\.(?:txt|json|md|xtx|code)\b|'
        r'\b(?:TEXT_START|TEXT_END|TEXT_ENDINGLE|SINGLE|MODE|Assistant|User|NOQ|'
        r'Qwen|Inferred|concept|semantic|store|Dynamically|discovered|evolve|writes|'
        r'Purpose|Role|reorganization|Translated|events|unresolved|details|context|'
        r'provenance)\b)'
    )
    return re.sub(
        noise_pattern,
        lambda match: f"{gray}{match.group(0)}{reset}",
        str(text),
        flags=re.IGNORECASE | re.DOTALL | re.MULTILINE,
    )


# ── MODULE-LEVEL STATE (referenced via global in PonderEngine/cnsl/pager) ──────
session_history = ""
memory_manifest = []
img_counter = 1
aud_counter = 1
vid_counter = 1
txt_counter = 1
last_prompt = ""
last_response = ""
last_activity_time = 0.0
context_size = TRAINING_RUNTIME_CONTEXT_CFG
current_mode = "normal"
mode_history = ["normal"]
standard_mode_enabled = STANDARD_MODE_DEFAULT_CFG
programmer_mode_enabled = False
active_programmer_project = None
resource_multiplier = 1.0
auto_timer_end = 0.0
is_ponder_paused = False
developer_flow_paused = False
wake_consolidation_pending = False
MODEL_CONTEXT_TOKENS = TRAINING_MODEL_CONTEXT_CFG
WAKE_AUTO_CNSL_TOKENS = 1536
AUTO_CNSL_CHUNK_TOKENS = 768
MANUAL_CNSL_CHUNK_TOKENS = 2048
cnsl_lock = __import__("threading").Lock()
theory_weights = {}
silence_points = 0
neutral_points = 0.0
speak_points = 0
yes_points = 0
no_points = 0
hm_points = 0
thought_seconds = 0
state_data = {}
confidence_map = {}
swap_token_counter = 0
axed_flagged = False

# Uploaded runtime integration: unresolved-fragment EGR ledger, stance clock,
# background-daemon telemetry, and pinned terminal state.
EGR_LEDGER_JSON = os.path.join(SYSTEM_DIR, "egr_ledger.json")
idle_speed_multiplier = 1.0
daemon_status = "IDLE"
bg_tokens_total = 0
ui_paused = False
ui_lock = threading.Lock()
header_expanded = False
manual_trigger = False
idle_daemon_running = True
idle_cycle_count = 0

# Optional headset emulator daemons are DOWN until raised by spkr/mic commands.
# Definitions are assigned after the sensory classes are loaded.

# Runtime objects are initialized by run_chat_mode(), but helpers such as
# PonderEngine, DaemonEngine, CNSL, paging, and live-training functions are
# defined at module scope and therefore resolve them as module globals.
tokenizer = None
model = None
optimizer = None
device = None
ponder_thread = None
daemon_thread = None

def cognitive_resonance_memory_context(concept, max_chars=1500):
    """
    Query named semantic memory for material relevant to a repeated concept.

    This is retrieval only. It does not redistribute or rewrite memory.
    """
    keywords = {
        w.lower()
        for w in re.findall(r"[A-Za-z0-9_'-]{3,}", concept)
    }

    if not keywords:
        return ""

    matches = []
    used = 0

    for filename, spec in MEMORY_SEMANTICS.items():
        candidates = [
            os.path.join(DATAS_DIR, filename),
            os.path.join(MEMORY_DIR, filename),
            os.path.join(VIRTUAL_DIR, filename),
        ]

        path = next((p for p in candidates if os.path.isfile(p)), None)
        if not path:
            continue

        semantic_description = " ".join([
            filename,
            str(spec.get("role", "")),
            str(spec.get("purpose", "")),
            str(spec.get("accepts", "")),
        ]).lower()

        semantic_score = sum(k in semantic_description for k in keywords)

        try:
            body = Path(path).read_text(
                encoding="utf-8",
                errors="ignore"
            )
        except OSError:
            continue

        body_lower = body.lower()
        content_score = sum(k in body_lower for k in keywords)

        score = semantic_score * 2 + content_score
        if score:
            matches.append((score, filename, body))

    matches.sort(key=lambda item: item[0], reverse=True)

    chunks = []

    for score, filename, body in matches:
        remaining = max_chars - used
        if remaining <= 0:
            break

        # Find a useful region instead of blindly loading the whole file.
        lower = body.lower()
        positions = [
            lower.find(k)
            for k in keywords
            if lower.find(k) >= 0
        ]

        if positions:
            center = min(positions)
            start = max(0, center - 350)
            snippet = body[start:start + min(700, remaining)]
        else:
            snippet = body[-min(700, remaining):]

        chunks.append(
            f"[{filename} | relevance={score}]\n{snippet.strip()}"
        )
        used += len(snippet)

    return "\n\n".join(chunks)[:max_chars]

def source_notebook_context_for_prompt(prompt_text, max_chars=1800):
    """Retrieve the most relevant source notebook for likely source/book/code discussion."""
    low = str(prompt_text or "").lower()
    if not any(term in low for term in (
        "book", "chapter", "story", "text", "author", "character", "plot",
        "theme", "passage", "source", "document", "script", "code", "program"
    )):
        return ""
    try:
        schema = _load_gentext_schema_safe()
        query_words = set(re.findall(r"[a-z0-9]{3,}", low))
        scored = []
        for fname, entry in schema.get("files", {}).items():
            if entry.get("role") != "SOURCE_LEARNED_NOTEBOOK":
                continue
            path = os.path.join(GENTEXT_DIR, fname)
            if not os.path.isfile(path):
                continue
            descriptor = " ".join([
                fname,
                str(entry.get("purpose", "")),
                " ".join(entry.get("accepts", []) or []),
            ]).lower()
            score = sum(1 for word in query_words if word in descriptor)
            scored.append((score, entry.get("last_written", ""), fname, path))
        if not scored:
            return ""
        scored.sort(reverse=True)
        _, _, fname, path = scored[0]
        raw = Path(path).read_text(encoding="utf-8", errors="ignore").strip()
        if not raw:
            return ""
        return (
            f"[SOURCE_SPECIFIC_LEARNED_CONTEXT file={fname}]\n"
            f"{raw[-max_chars:]}\n"
            "[/SOURCE_SPECIFIC_LEARNED_CONTEXT]\n"
            "Keep source observations, model interpretations, user opinions, and generalized facts distinct."
        )
    except Exception:
        return ""


def run_chat_mode():
    publish_ai_state("STAGE", "CHAT")
    publish_ai_state("ACTIVITY", "WAITING")
    publish_ai_behavior("normal")
    try:
        computation_boot()          # record this program initialization in the ledger
    except Exception:
        pass
    """
    Full chat_and_display_interactivev3 session using the Llama base model.
    All triage, gentext, ponder, swap pager, CNSL, economy, IPC, media,
    memory systems, and display protocol operate exactly as in the
    standalone chat_and_display_interactivev3.py — only the model is
    explicitly scanned for Llama checkpoints first.
    """
    global session_history, memory_manifest, img_counter, aud_counter
    global vid_counter, txt_counter, last_prompt, last_response
    global last_activity_time, context_size, current_mode, mode_history
    global resource_multiplier, auto_timer_end, is_ponder_paused
    global wake_consolidation_pending, MODEL_CONTEXT_TOKENS
    global standard_mode_enabled
    global developer_flow_paused
    global programmer_mode_enabled, active_programmer_project
    global WAKE_AUTO_CNSL_TOKENS, AUTO_CNSL_CHUNK_TOKENS, MANUAL_CNSL_CHUNK_TOKENS
    global cnsl_lock, theory_weights, silence_points, neutral_points
    global speak_points, yes_points, no_points, hm_points, thought_seconds
    global state_data, confidence_map, swap_token_counter, axed_flagged
    global tokenizer, model, optimizer, device, ponder_thread, daemon_thread
    global idle_speed_multiplier, daemon_status, bg_tokens_total, ui_paused
    global ui_lock, header_expanded, manual_trigger, idle_daemon_running, idle_cycle_count
    # GUI telemetry is module-level HUD state.  Keep it explicitly global here so
    # the interactive `gui:` commands can both inspect and change it safely.
    global gui_telemetry_active, gui_selftools_active
    global headset_input_daemon, headset_output_daemon
    global vision_input_daemon, vision_output_daemon, video_transcription_daemon
    scan_plugins()
    register_peer_engine("LLAMA", {
        "model_family": "Llama",
        "default_strengths": ["long_context", "semantic_reasoning", "open_ended_generation"],
        "shared_roles": ["semantic_intent", "lexical_selection", "secondary_review", "prosody_planning"],
    })
    initialize_goddess_memory_files()
    initialize_gui_files()

    # --- INITIALIZE ALL ECONOMIES & STATE ---
    state_data = {
        "confidence": {}, 
        "silence_points": 0, "neutral_points": 0.0, "speak_points": 0,
        "no_points": 0, "yes_points": 0, "hm_points": 0, "thought_seconds": 0,
        "context_size": TRAINING_RUNTIME_CONTEXT_CFG
    }

    if os.path.exists(CONF_LOG):
        try:
            with open(CONF_LOG, "r", encoding="utf-8") as f:
                loaded = json.load(f)
                if "confidence" in loaded: state_data.update(loaded)
                else: state_data["confidence"] = loaded
        except: pass

    confidence_map = state_data.get("confidence", {})
    silence_points = state_data.get("silence_points", 0)
    neutral_points = float(state_data.get("neutral_points", 0.0))
    speak_points = state_data.get("speak_points", 0)
    no_points = state_data.get("no_points", 0)
    yes_points = state_data.get("yes_points", 0)
    hm_points = state_data.get("hm_points", 0)
    thought_seconds = state_data.get("thought_seconds", 0)
    context_size = state_data.get("context_size", TRAINING_RUNTIME_CONTEXT_CFG)

    # --- CONTEXT CONSOLIDATION THRESHOLDS ---
    # MODEL_CONTEXT_TOKENS is the model/runtime ceiling.
    # WAKE_AUTO_CNSL_TOKENS is intentionally much smaller: crossing 1536 tokens
    # marks the active session for consolidation on the next true WAKE cycle.
    # Manual `cnsl` may process a substantially larger accumulated context.
    MODEL_CONTEXT_TOKENS = TRAINING_MODEL_CONTEXT_CFG
    WAKE_AUTO_CNSL_TOKENS = 1536
    AUTO_CNSL_CHUNK_TOKENS = 768
    MANUAL_CNSL_CHUNK_TOKENS = 2048
    wake_consolidation_pending = False
    cnsl_lock = threading.Lock()

    # --- SYSTEM MODES & RESOURCE ALLOCATION ---
    # CONTRACT:
    # BE is a sustained operating mode, not merely an alias for wake.
    # It keeps the ponder engine active, doubles the current resource multiplier,
    # and permits self-imposed image/audio/video/text generation.
    #
    # AUTO shares the active-generation behavior but can be timed with "m N".
    # "eb" walks backward through mode history; "o" returns to NORMAL.
    current_mode = "normal"
    mode_history = ["normal"]
    resource_multiplier = 1.0
    auto_timer_end = 0.0
    is_ponder_paused = False

    theory_weights = {}
    if os.path.exists(THEORY_JSON):
        try:
            with open(THEORY_JSON, "r", encoding="utf-8") as f: theory_weights = json.load(f)
        except: pass

    # Load the tokenizer saved with the selected checkpoint when available.
    # A k-scale compressed model also stores aitech_token_compression.json;
    # reapply that adapter before any input reaches the model so out-of-range
    # source IDs are folded exactly as they were during training.
    _tokenizer_source = MODEL_PATH if os.path.isfile(os.path.join(MODEL_PATH, "tokenizer_config.json")) else "gpt2"
    _base_tokenizer = GPT2Tokenizer.from_pretrained(_tokenizer_source, model_max_length=TRAINING_TOKENIZER_MAX_CFG)
    tokenizer = CompressedTokenizerAdapter.load_if_present(_base_tokenizer, MODEL_PATH)
    tokenizer.pad_token = tokenizer.eos_token
    # GPT2Tokenizer otherwise warns at its historical 1536-token default even
    # though this AItech Llama configuration is intentionally expanded to 8192.
    tokenizer.model_max_length = TRAINING_TOKENIZER_MAX_CFG

    if os.path.exists(MODEL_PATH):
        print("[System] Loading pre-trained base model weights...")
        model = LlamaForCausalLM.from_pretrained(MODEL_PATH)
        # COMPATIBILITY:
        # Older checkpoints may have been saved with a 1536-position config.
        # Preserve their learned weights while advertising the new 8192-token
        # runtime context for subsequent saves and continued development.
        model.config.max_position_embeddings = MODEL_CONTEXT_TOKENS
    else:
        print("[System] No model checkpoint found. Initializing BLANK model slate...")
        # Apply the user-selected blank-model seed immediately before model
        # construction. This makes random weight initialization reproducible
        # without perturbing already-trained checkpoints.
        if MODEL_RANDOM_SEED is not None:
            random.seed(MODEL_RANDOM_SEED)
            torch.manual_seed(MODEL_RANDOM_SEED)
            if torch.cuda.is_available():
                torch.cuda.manual_seed_all(MODEL_RANDOM_SEED)
            print(f"[System] Blank model seed/ID: {MODEL_SEED_ID} ({MODEL_RANDOM_SEED})")
        config = LlamaConfig(
            vocab_size=len(tokenizer), hidden_size=256, intermediate_size=512,
            num_hidden_layers=6, num_attention_heads=8, pad_token_id=tokenizer.eos_token_id,
            bos_token_id=tokenizer.eos_token_id, eos_token_id=tokenizer.eos_token_id,
            max_position_embeddings=MODEL_CONTEXT_TOKENS
        )
        model = LlamaForCausalLM(config)

    def _autokernel_select_torch_device(role="Trainer"):
        """Select and describe the real accelerator behind PyTorch's device API."""
        requested_label = os.environ.get("AUTOKERNEL_SELECTED_GPU_LABEL", "").strip()
        requested_vendor = os.environ.get("AUTOKERNEL_SELECTED_GPU_VENDOR", "").strip().lower()
        requested_bdf = os.environ.get("AUTOKERNEL_SELECTED_GPU_BDF", "").strip()
        requested_index = os.environ.get("AUTOKERNEL_SELECTED_GPU_INDEX", "").strip()
        if torch.cuda.is_available():
            dev = torch.device("cuda")
            backend = "ROCm/HIP" if getattr(torch.version, "hip", None) else "CUDA"
            try: actual_name = torch.cuda.get_device_name(0)
            except Exception: actual_name = "GPU 0"
            try:
                free_b,total_b = torch.cuda.mem_get_info(0)
                mem_text = f" | VRAM free {free_b/1073741824:.2f} GiB / {total_b/1073741824:.2f} GiB"
            except Exception:
                mem_text = ""
        elif hasattr(torch.backends, "mps") and torch.backends.mps.is_available():
            dev = torch.device("mps"); backend = "Apple MPS"; actual_name = "Apple GPU"; mem_text = ""
        else:
            dev = torch.device("cpu"); backend = "CPU"; actual_name = "CPU"; mem_text = ""
        requested = requested_label or (f"{requested_vendor} index {requested_index}" if requested_vendor else "no explicit GPU preference")
        print(f"[AutoKernel GPU] {role} requested: {requested}")
        if requested_bdf:
            print(f"[AutoKernel GPU] requested PCI/BDF: {requested_bdf}")
        print(f"[AutoKernel GPU] PyTorch backend: {backend} | actual device: {actual_name}{mem_text}")
        if backend == "ROCm/HIP":
            print(f"[AutoKernel GPU] ROCm/HIP runtime: {getattr(torch.version, 'hip', None)} | torch device API name remains 'cuda' by PyTorch design")

        old_hook = sys.excepthook
        def _autokernel_oom_hook(exc_type, exc, tb):
            try:
                is_oom = issubclass(exc_type, torch.OutOfMemoryError) or "out of memory" in str(exc).lower()
            except Exception:
                is_oom = "out of memory" in str(exc).lower()
            if is_oom:
                print("\n[AutoKernel GPU OOM] Allocation failed on the runtime selected below:", file=sys.stderr)
                print(f"[AutoKernel GPU OOM] requested={requested} | vendor={requested_vendor or 'unknown'} | bdf={requested_bdf or 'unknown'}", file=sys.stderr)
                print(f"[AutoKernel GPU OOM] backend={backend} | actual={actual_name}", file=sys.stderr)
                if torch.cuda.is_available():
                    try:
                        free_b,total_b = torch.cuda.mem_get_info(0)
                        print(f"[AutoKernel GPU OOM] VRAM free={free_b/1073741824:.2f} GiB total={total_b/1073741824:.2f} GiB", file=sys.stderr)
                    except Exception: pass
            old_hook(exc_type, exc, tb)
        sys.excepthook = _autokernel_oom_hook
        return dev

    device = _autokernel_select_torch_device("Trainer")
    model.to(device)
    def inject_tokenizer_patches(tokenizer, model):
        """
        Injects manual symbol patches directly into the model's neural vocabulary 
        so the AI recognizes them as atomic, mathematical concepts rather than unknown bytes.
        """
        gpu_chars = os.path.join(GPU_DIR, "characters.txt")
        if not os.path.exists(gpu_chars):
            return
        
        new_tokens = []
        try:
            with open(gpu_chars, "r", encoding="utf-8") as f:
                for line in f:
                    if line.startswith("[") and "][" in line:
                        parts = line.strip("[]\n").split("][")
                        if len(parts) >= 3:
                            symbol = parts[1]
                            name_token = f"<{parts[2].upper()}>" # e.g., <COMMA>
                            new_tokens.extend([symbol, name_token])
                        
            if new_tokens:
                # Only add tokens that don't already exist in the vocabulary
                added_count = tokenizer.add_tokens(list(set(new_tokens)))
                if added_count > 0:
                    # CRITICAL: We must physically resize the model's embedding matrix 
                    # to accommodate the new mathematical dimensions.
                    model.resize_token_embeddings(len(tokenizer))
                    sys.stdout.write(f"\r\033[K[System] Injected {added_count} manual mechanical patches into active vocabulary.\n")
                    sys.stdout.flush()
        except Exception:
            pass

    # Execute the patch injection before the first prompt is ever processed
    inject_tokenizer_patches(tokenizer, model)
    optimizer = AdamW(model.parameters(), lr=1e-4)

    eos_history = deque(maxlen=10)
    img_counter = 1
    aud_counter = 1
    vid_counter = 1
    txt_counter = 1
    last_prompt = ""
    last_response = ""
    last_activity_time = time.time()


    def _dashboard_crop(value, width, lines):
        value = _dashboard_plain(value)
        if not value:
            return ["..."] + [""] * max(0, lines - 1)
        wrapped = []
        for para in value.splitlines() or [value]:
            wrapped.extend(textwrap.wrap(para, width=max(4, width), replace_whitespace=False,
                                         drop_whitespace=False) or [""])
        if len(wrapped) > lines:
            wrapped = wrapped[:lines]
            if wrapped:
                tail = wrapped[-1]
                wrapped[-1] = (tail[:max(0, width-3)] + "...") if width >= 4 else tail[:width]
        while len(wrapped) < lines:
            wrapped.append("")
        return [x[:width] for x in wrapped]

    def _dashboard_line(text="", fill="-"):
        cols, _ = _term_size()
        text = f" {text} " if text else ""
        if len(text) >= cols:
            return text[:cols]
        left = (cols - len(text)) // 2
        right = cols - len(text) - left
        return fill * left + text + fill * right

    def _dashboard_render(snapshot_only=False):
        global AUTOKERNEL_DASHBOARD_HOTSPOTS, AUTOKERNEL_DASHBOARD_LAST_SIZE
        global header_expanded, daemon_status, bg_tokens_total, ui_paused
        global idle_speed_multiplier, context_size
        if not AUTOKERNEL_DASHBOARD_ENABLED or ui_paused or check_hud_clutch_status() != "ENGAGED (OK)":
            return
        layout = _dashboard_layout()
        cols, rows = layout["cols"], layout["rows"]
        AUTOKERNEL_DASHBOARD_LAST_SIZE = (cols, rows)
        active_str = f"GoddessMatrix PyTorch | Stance: {idle_speed_multiplier}x"
        cpu_str = f"CPU:{psutil.cpu_percent()}%" if PSUTIL else ""
        left_str = f"⚡ [Local Engine] Active: {active_str} {cpu_str}".rstrip()
        right_str = f"Daemon: {daemon_status} | Mem Limit: {context_size}"
        padding = max(1, cols - len(left_str) - len(right_str) - 1)

        labels = [("PONDER","WAKE"),("THEORY","QWEN"),("BRAIN","TRAINING"),("CE THOUGHT","AMDREAM")]
        inner = max(20, cols - 3)
        left_w = max(9, inner // 2)
        right_w = max(9, inner - left_w - 1)
        content_rows = max(4, layout["thought_bottom"] - layout["thought_top"] + 1)
        per_group = max(1, content_rows // 4)
        AUTOKERNEL_DASHBOARD_HOTSPOTS = {}

        with ui_lock:
            _real_stdout.write("\033[s")
            _real_stdout.write(f"\033[{layout['history_top']};{layout['history_bottom']}r")
            _real_stdout.write(f"\033[{layout['status_row']};1H\033[K\033[1;36m")
            _real_stdout.write((left_str + " " * padding + right_str)[:cols])
            _real_stdout.write("\033[0m")
            _real_stdout.write(f"\033[{layout['thought_title']};1H\033[K" + _dashboard_line("Current Thought"))

            row = layout["thought_top"]
            for pair_index, (left_label, right_label) in enumerate(labels):
                available = layout["thought_bottom"] - row + 1
                groups_left = 4 - pair_index
                group_h = max(1, available // groups_left)
                label_row = row
                left_tag = f"[{left_label}]"
                right_tag = f"[{right_label}]"
                _real_stdout.write(f"\033[{label_row};1H\033[K| {left_tag:<{left_w-2}}| {right_tag:<{right_w-2}}|")
                AUTOKERNEL_DASHBOARD_HOTSPOTS[left_label] = (3, label_row, min(cols, 2+len(left_tag)), label_row)
                AUTOKERNEL_DASHBOARD_HOTSPOTS[right_label] = (left_w+3, label_row, min(cols, left_w+2+len(right_tag)), label_row)
                body_lines = max(0, group_h - 1)
                left_lines = _dashboard_crop(AUTOKERNEL_DASHBOARD_CURRENT[left_label], max(4,left_w-3), body_lines)
                right_lines = _dashboard_crop(AUTOKERNEL_DASHBOARD_CURRENT[right_label], max(4,right_w-3), body_lines)
                for i in range(body_lines):
                    rr = label_row + 1 + i
                    if rr > layout["thought_bottom"]: break
                    _real_stdout.write(f"\033[{rr};1H\033[K| {left_lines[i]:<{left_w-2}}| {right_lines[i]:<{right_w-2}}|")
                row += group_h

            # USER/MOUTH current exchange. Green is deliberately non-bold.
            erow = layout["exchange_top"]
            exch_bottom = layout["exchange_bottom"]
            if erow <= exch_bottom:
                _real_stdout.write(f"\033[{erow};1H\033[K|\033[0;32m[USER]\033[0m")
                AUTOKERNEL_DASHBOARD_HOTSPOTS["USER"]=(2,erow,7,erow)
                erow += 1
            user_rows = max(1, (exch_bottom-erow+1)//2)
            for line in _dashboard_crop(AUTOKERNEL_DASHBOARD_CURRENT["USER"], max(8,cols-3), user_rows):
                if erow>exch_bottom: break
                _real_stdout.write(f"\033[{erow};1H\033[K|\033[0;32m{line[:cols-2]:<{cols-2}}\033[0m|")
                erow += 1
            if erow <= exch_bottom:
                _real_stdout.write(f"\033[{erow};1H\033[K|[MOUTH]")
                AUTOKERNEL_DASHBOARD_HOTSPOTS["MOUTH"]=(2,erow,8,erow)
                erow += 1
            for line in _dashboard_crop(AUTOKERNEL_DASHBOARD_CURRENT["MOUTH"], max(8,cols-3), max(0,exch_bottom-erow+1)):
                if erow>exch_bottom: break
                _real_stdout.write(f"\033[{erow};1H\033[K|{line[:cols-2]:<{cols-2}}|")
                erow += 1

            _real_stdout.write(f"\033[{layout['history_title']};1H\033[K" + _dashboard_line("Resizable Process History list...."))
            _real_stdout.write(f"\033[{layout['input_title']};1H\033[K" + _dashboard_line("User Input:"))
            # Snapshot refreshes happen while the user may be halfway through a
            # command. Never repaint the owned input row in that case.
            if not snapshot_only:
                _real_stdout.write(f"\033[{layout['input_row']};1H\033[K\033[1;32m[Terminal] > \033[0m")
            _real_stdout.write("\033[u")
            _real_stdout.flush()

    def _dashboard_view(label):
        global AUTOKERNEL_DASHBOARD_VIEWING
        label = str(label).upper()
        if label not in AUTOKERNEL_DASHBOARD_CURRENT:
            return
        AUTOKERNEL_DASHBOARD_VIEWING = True
        value = AUTOKERNEL_DASHBOARD_CURRENT.get(label, "") or "(no current value)"
        try:
            import termios, tty
            fd = sys.stdin.fileno()
            old = termios.tcgetattr(fd)
        except Exception:
            old = None; fd = None
        offset = 0
        try:
            if old is not None:
                tty.setcbreak(fd)
            while True:
                cols, rows = _term_size()
                width=max(20,cols-2); page=max(3,rows-5)
                lines=[]
                for para in _dashboard_plain(value).splitlines() or [value]:
                    lines.extend(textwrap.wrap(para,width=width,replace_whitespace=False,drop_whitespace=False) or [""])
                offset=max(0,min(offset,max(0,len(lines)-page)))
                with ui_lock:
                    _real_stdout.write("\033[s\033[2;1H\033[J")
                    _real_stdout.write("\033[1;36m" + _dashboard_line(f"{label} — Full Current Value") + "\033[0m\n")
                    for line in lines[offset:offset+page]:
                        _real_stdout.write(line[:width] + "\n")
                    _real_stdout.write(_dashboard_line("Esc return | ↑/↓ scroll | PgUp/PgDn") + "\n")
                    _real_stdout.flush()
                if fd is None:
                    break
                ch=os.read(fd,1)
                if ch == b"\x1b":
                    seq=b""
                    while select.select([fd],[],[],0.02)[0]:
                        seq += os.read(fd,1)
                    if seq in (b"",): break
                    if seq in (b"[A",): offset=max(0,offset-1)
                    elif seq in (b"[B",): offset+=1
                    elif seq in (b"[5~",): offset=max(0,offset-page)
                    elif seq in (b"[6~",): offset+=page
                elif ch in (b"q",b"Q"):
                    break
        finally:
            if old is not None:
                try: termios.tcsetattr(fd,termios.TCSADRAIN,old)
                except Exception: pass
            AUTOKERNEL_DASHBOARD_VIEWING = False
            _dashboard_render(snapshot_only=False)

    def _dashboard_mouse_target(x,y):
        for label,(x1,y1,x2,y2) in AUTOKERNEL_DASHBOARD_HOTSPOTS.items():
            if x1 <= x <= x2 and y1 <= y <= y2:
                return label
        return None

    def _dashboard_readline():
        """Small TTY line editor with SGR mouse handling and resize-aware redraw."""
        try:
            import termios, tty
            fd=sys.stdin.fileno(); old=termios.tcgetattr(fd)
        except Exception:
            return input("")
        buf=[]; cursor=0; last_size=_term_size()
        def redraw():
            layout=_dashboard_layout(); shown="".join(buf)
            with ui_lock:
                _real_stdout.write(f"\033[{layout['input_row']};1H\033[K\033[1;32m[Terminal] > \033[0m{shown}")
                back=len(buf)-cursor
                if back>0: _real_stdout.write(f"\033[{back}D")
                _real_stdout.flush()
        try:
            tty.setcbreak(fd)
            _real_stdout.write("\033[?1000h\033[?1006h")
            _real_stdout.flush(); redraw()
            while True:
                if _term_size()!=last_size:
                    last_size=_term_size(); _dashboard_render(); redraw()
                ready,_,_=select.select([fd],[],[],0.10)
                if not ready: continue
                ch=os.read(fd,1)
                if ch in (b"\r",b"\n"):
                    return "".join(buf)
                if ch == b"\x03": raise KeyboardInterrupt
                if ch == b"\x04" and not buf: raise EOFError
                if ch in (b"\x7f",b"\b"):
                    if cursor>0: del buf[cursor-1]; cursor-=1; redraw()
                    continue
                if ch == b"\x1b":
                    seq=b""
                    while select.select([fd],[],[],0.02)[0]:
                        seq+=os.read(fd,1)
                        if seq.endswith((b"M",b"m",b"~")) or seq in (b"[A",b"[B",b"[C",b"[D",b"[H",b"[F"):
                            break
                    if seq.startswith(b"[<"):
                        m=re.match(br"\[<(\d+);(\d+);(\d+)([Mm])",seq)
                        if m and m.group(4)==b"M":
                            target=_dashboard_mouse_target(int(m.group(2)),int(m.group(3)))
                            if target:
                                _dashboard_view(target); redraw()
                        continue
                    if seq==b"[D" and cursor>0: cursor-=1; redraw(); continue
                    if seq==b"[C" and cursor<len(buf): cursor+=1; redraw(); continue
                    if seq==b"[H": cursor=0; redraw(); continue
                    if seq==b"[F": cursor=len(buf); redraw(); continue
                    continue
                try:
                    char=ch.decode("utf-8")
                except UnicodeDecodeError:
                    # Collect the remaining bytes of a UTF-8 codepoint.
                    extra=b""
                    for _ in range(3):
                        if select.select([fd],[],[],0.01)[0]: extra+=os.read(fd,1)
                    try: char=(ch+extra).decode("utf-8")
                    except Exception: continue
                if char.isprintable() or char in ("\t",):
                    buf.insert(cursor,char); cursor+=1; redraw()
        finally:
            _real_stdout.write("\033[?1000l\033[?1006l")
            _real_stdout.flush()
            try: termios.tcsetattr(fd,termios.TCSADRAIN,old)
            except Exception: pass

    def draw_pinned_header():
        # Kept as the public refresh hook used throughout the existing engine.
        # The implementation now redraws the responsive dashboard snapshot.
        if AUTOKERNEL_DASHBOARD_ENABLED:
            _dashboard_render(snapshot_only=True)
            return
        global header_expanded, daemon_status, bg_tokens_total, ui_paused
        global idle_speed_multiplier, context_size
        if ui_paused or check_hud_clutch_status() != "ENGAGED (OK)":
            return
        term_width = shutil.get_terminal_size((80,24)).columns
        active_str=f"GoddessMatrix PyTorch | Stance: {idle_speed_multiplier}x"
        cpu_str=f"CPU:{psutil.cpu_percent()}%" if PSUTIL else ""
        left_str=f"⚡ [Local Engine] Active: {active_str} {cpu_str}".rstrip()
        right_str=f"Daemon: {daemon_status} | Mem Limit: {context_size}"
        padding=max(1,term_width-len(left_str)-len(right_str)-2)
        with ui_lock:
            _real_stdout.write("\033[s\033[2;{}r\033[1;1H\033[K".format(_scroll_bot()))
            _real_stdout.write(f"\033[1;36m{left_str}{' '*padding}{right_str}\033[0m\033[u")
            _real_stdout.flush()

    def clear_and_init_ui():
        if not sys.stdout.isatty():
            return
        with ui_lock:
            _real_stdout.write("\033[2J\033[1;1H")
            _real_stdout.flush()
        draw_pinned_header()
        with ui_lock:
            _real_stdout.write(f"\033[{_scroll_top()};{_scroll_bot()}r")
            _real_stdout.write(f"\033[{_scroll_bot()};1H")
            _real_stdout.flush()

    def idle_background_daemon():
        global idle_daemon_running, daemon_status, bg_tokens_total
        global manual_trigger, ui_paused, idle_speed_multiplier, idle_cycle_count
        while True:
            if not idle_daemon_running:
                daemon_status = "IDLE"
                time.sleep(0.5)
                continue
            daemon_status = "RUNNING"
            time.sleep(3.0 / max(0.1, idle_speed_multiplier))
            if daemon_status == "PAUSED" or ui_paused:
                continue

            process_egr_valve()
            idle_cycle_count += 1

            # Periodically give the semantic archivist a chance to drain swap.
            if idle_cycle_count % 6 == 0 and not developer_flow_paused and not is_ponder_paused:
                try:
                    process_swap_with_qwen()
                except Exception:
                    pass

    print("\n--- UNIFIED MULTI-MODAL CHAT SESSION STARTED ---")
    print(f"  [FFmpeg Engine] {'ONLINE (Video -> .mp4)' if FFMPEG_AVAILABLE else 'OFFLINE (Video -> .gif)'}")
    print("  Commands: storeit, analyze [seconds], wake, cnsl, weights rebuild | be, ce, auto, eb, ec, o, stop, go, m [minutes]")
    print("  Stances: rest, stand, sit, walk, jog, run, sprint")
    print("  Headset emulator: spkr -u/-d (TCP+UDP text inputs) | mic -u/-d (HTTP text output)")
    print("  EXPERIMENTAL vision: eyes -u/-d inputs | img -u/-d outputs | vid -u/-d video transcription")
    print(f"  STANDARD/STAN external adapters: {'ON' if standard_mode_enabled else 'OFF'} | stan=recheck/enable | stan off | stan status")
    print("  PROGRAMMER/PROG: prog | prog new <project> <language> | prog comment <project> <filetype> <note> | prog comments [project] | prog value/tokens [project] | prog active/inactive <project> | prog prefs | prog build/run/status/list | prog off")
    print("  Economies: point, sp, si, ma, ne, n, -n, y, -y, hm, -hm, -c [num], c [num]")
    print(f"  Intake: Drop files into {INTAKE_DIR}/{{books, images, audio}}")
    print(f"  [Banks] Silence: {silence_points} | Neutral: {neutral_points} | Speak: {speak_points} | Thought Secs: {thought_seconds}")
    print(f"          Hm: {hm_points} | Yes: {yes_points} | No: {no_points} | Context Window: {context_size}\n")

    ponder_thread = PonderEngine()
    ponder_thread.start()

    daemon_thread = DaemonEngine(host=QWEN_LOCAL_IP_CFG, port=QWEN_LOCAL_PORT_CFG)
    daemon_thread.start()

    left_ear = LeftEarEngine(host=SENSORY_LEFT_EAR_TCP_IP_CFG, port=SENSORY_LEFT_EAR_TCP_PORT_CFG); left_ear.start()
    right_ear = RightEarEngine(host=SENSORY_RIGHT_EAR_UDP_IP_CFG, port=SENSORY_RIGHT_EAR_UDP_PORT_CFG); right_ear.start()
    mouth = MouthEngine(host=SENSORY_MOUTH_HTTP_IP_CFG, port=SENSORY_MOUTH_HTTP_PORT_CFG); mouth.start()

    if standard_mode_enabled:
        print("[STANDARD/STAN] Enabled in prompts.txt — checking configured dependencies...")
        _stan_dependency_health(offer_install=True)

    session_history, memory_manifest = load_goddess_memory_context(
        total_budget=max(12000, min(48000, context_size * 8))
    )
    print(f"  [Goddess Memory] Loaded {sum(1 for m in memory_manifest if m.get('loaded'))} files")
    print("  Commands: memory status | memory reload | memory show <role>")
    print(
        f"  [Sensory Ports] Left Ear TCP {SENSORY_LEFT_EAR_TCP_IP_CFG}:{SENSORY_LEFT_EAR_TCP_PORT_CFG} | "
        f"Right Ear UDP {SENSORY_RIGHT_EAR_UDP_IP_CFG}:{SENSORY_RIGHT_EAR_UDP_PORT_CFG} | "
        f"Mouth HTTP {SENSORY_MOUTH_HTTP_IP_CFG}:{SENSORY_MOUTH_HTTP_PORT_CFG}"
    )
    print(
        f"  [Headset Emulator] DOWN | spkr -u: TCP {HEADSET_EMULATOR_TCP_IP_CFG}:{HEADSET_EMULATOR_TCP_PORT_CFG} + "
        f"UDP {HEADSET_EMULATOR_UDP_IP_CFG}:{HEADSET_EMULATOR_UDP_PORT_CFG} | "
        f"mic -u: HTTP {HEADSET_EMULATOR_HTTP_OUTPUT_IP_CFG}:{HEADSET_EMULATOR_HTTP_OUTPUT_PORT_CFG}/output"
    )
    print(
        f"  [EXPERIMENTAL Vision] DOWN | eyes -u: TCP {VISION_LEFT_IMAGE_TCP_IP_CFG}:{VISION_LEFT_IMAGE_TCP_PORT_CFG} + "
        f"UDP {VISION_RIGHT_IMAGE_UDP_IP_CFG}:{VISION_RIGHT_IMAGE_UDP_PORT_CFG} | "
        f"img -u: TCP/UDP {VISION_IMAGE_OUTPUT_TCP_PORT_CFG}/{VISION_IMAGE_OUTPUT_UDP_PORT_CFG} | "
        f"vid -u: HTTP {VISION_VIDEO_HTTP_IP_CFG}:{VISION_VIDEO_HTTP_PORT_CFG}/transcribe"
    )

    _real_stdout = sys.stdout
    use_pinned_terminal = bool(getattr(_real_stdout, "isatty", lambda: False)())
    if use_pinned_terminal:
        global AUTOKERNEL_DASHBOARD_ENABLED, AUTOKERNEL_DASHBOARD_RENDER
        AUTOKERNEL_DASHBOARD_ENABLED = True
        AUTOKERNEL_DASHBOARD_RENDER = _dashboard_render
        clear_and_init_ui()
        sys.stdout = _ScrollRegionWriter(_real_stdout)

    bg_thread = threading.Thread(target=idle_background_daemon, daemon=True)
    bg_thread.start()

    while True:
        if use_pinned_terminal:
            draw_pinned_header()
        check_cpu_clutch()
        dynamic_pager()
        # ── UNSCHEMA TRIAGE ──────────────────────────────────────────────────
        # Scan for files Qwen invented outside the named schema.  Runs before
        # intake so any redistributed content is immediately available in context.
        # Named schema files are never affected — only unrecognised filenames.
        _triage_scan()
        ingested_text = process_intake_files()
        if any(Path(NPU_DIR).iterdir()): # Only run if there are actual files in the NPU
            disk_orchestrator.evaluate_files(NPU_DIR)
        npu_text = process_npu_queue()
        combined_ingest = ingested_text + npu_text

        if combined_ingest:
            session_history += combined_ingest
            append_memory_file(
                CHAT_LOG,
                combined_ingest,
                what="chronological intake event",
                why="journal.txt records when new intake entered the active session"
            )
            mark_wake_consolidation_if_needed()

        try:
            last_activity_time = time.time()
            if use_pinned_terminal:
                _, rows = _term_size()
                _real_stdout.write(
                    f"\033[{rows};1H\033[K"
                    f"{TERM_USER_LIGHT_BROWN}[Terminal] > "
                )
                _real_stdout.flush()
                user_input = _dashboard_readline()
                _real_stdout.write(TERM_RESET)
                _real_stdout.write(f"\033[{_scroll_bot()};1H")
                _real_stdout.flush()
            else:
                sys.stdout.write("\n" + TERM_USER_LIGHT_BROWN + "You: ")
                sys.stdout.flush()
                user_input = input("")
                sys.stdout.write(TERM_RESET)
                sys.stdout.flush()

            if user_input.strip() == "m": # --- MULTI-LINE MODE ---
                print("[System] Multi-Line Mode active. Paste your text below. Type 'END' on a new line to submit.")
                lines = []
                while True:
                    sys.stdout.write(TERM_USER_LIGHT_BROWN)
                    sys.stdout.flush()
                    line = input()
                    sys.stdout.write(TERM_RESET)
                    sys.stdout.flush()
                    if line.strip() == "END":
                        break
                    lines.append(line)
                user_input = "\n".join(lines)
            last_activity_time = time.time()
        except (EOFError, KeyboardInterrupt):
            break
    
        clean_input = user_input.strip()
        if use_pinned_terminal and clean_input:
            _dashboard_publish("USER", clean_input, add_history=True)
        user_declared_provenance = detect_user_declared_provenance(clean_input)
        chat_governance = detect_chat_governance(clean_input)
        record_context_event(
            "USER_CHAT", clean_input,
            {"declared_provenance": user_declared_provenance, "governance": chat_governance}
        )
        # One computation = one user prompt through the terminal front end.
        # Ticked here, at the single point every submitted prompt passes through,
        # so commands and conversation both count as thinking that has happened.
        try:
            computation_tick()
        except Exception:
            pass
        update_gui_chat("YOU", clean_input) # placed right after capture & clean of user input.
        cmd = clean_input.lower()

        if programmer_mode_enabled and active_programmer_project and clean_input:
            _prog_record_text_tokens(active_programmer_project,clean_input,"user_input","programmer-mode user input")

        # PROGRAMMER/PROG mode and staged project commands.
        if cmd in ("prog","programmer","prog on","programmer on"):
            programmer_mode_enabled=True
            current_mode="programmer"
            mode_history.append("programmer")
            print(f"[PROGRAMMER/PROG] ON | root={CODE_DIR}")
            print("  prog new <project> <language> | prog start/resume/pause/stop <project> | prog prompt <request>")
            print("  write = commit latest candidate | rewrite <instructions> = revise latest candidate against current project")
            print("  configure<file> | compile<file> | build<file> | test<file> | list<folder> (list origin = code/)")
            print("  prog build/run [project] | prog status [project] | prog comment <project> <filetype> <note> | prog comments [project]")
            print("  prog value/tokens [project] | prog active/inactive <project> | prog prefs | prog list | prog off")
            update_gui_chat("SYS","PROGRAMMER/PROG mode activated")
            continue
        if cmd in ("prog off","programmer off"):
            if active_programmer_project and _prog_project_open(active_programmer_project):
                _prog_session_update(active_programmer_project,status="paused",last_operation="prog off",progress=0,progress_label="PAUSED")
                _prog_gui_update(active_programmer_project,0,"PAUSED")
            programmer_mode_enabled=False
            active_programmer_project=None
            if current_mode=="programmer":
                current_mode=mode_history[-2] if len(mode_history)>1 else "normal"
            print("[PROGRAMMER/PROG] OFF (running project, if any, was paused)")
            continue
        if cmd=="prog list":
            projects=_prog_list_projects()
            print("[PROGRAMMER/PROG] Projects: "+(", ".join(projects) if projects else "(none)"))
            continue
        prog_start=re.match(r"^prog\s+(start|resume|pause|stop)\s+([A-Za-z0-9._-]+)$",clean_input,re.I)
        if prog_start:
            action=prog_start.group(1).lower()
            target=_prog_safe_name(prog_start.group(2))
            if action=="start":
                ok,msg=_prog_start_project(target,False)
            elif action=="resume":
                ok,msg=_prog_start_project(target,True)
            elif action=="pause":
                ok,msg=_prog_pause_project(target)
            else:
                ok,msg=_prog_stop_project(target)
            if ok:
                state=msg
                print(f"[PROGRAMMER/PROG] {target}: {action.upper()} -> {state.get('status')}")
                print(f"  language={state.get('language')} | last={state.get('last_updated_file') or '(none)'} @ {state.get('last_updated_time') or '(none)'}")
            else:
                print(f"[PROGRAMMER/PROG] {msg}")
            continue
        prog_prompt=re.match(r"^prog\s+prompt(?:\s+(.+))?$",clean_input,re.I|re.S)
        if prog_prompt:
            if not active_programmer_project:
                print("[PROGRAMMER/PROG] No open project. Use prog start <project> or prog resume <project>.")
                continue
            request=(prog_prompt.group(1) or "").strip()
            ok,msg=_prog_generate_request(active_programmer_project,request)
            if ok:
                print(f"[PROGRAMMER/PROG] Generation applied to {active_programmer_project}.")
                for detail in msg.get("details",[]): print(f"  {detail}")
            else:
                print(f"[PROGRAMMER/PROG] Generation failed: {msg}")
            continue
        if cmd=="write":
            if not active_programmer_project:
                print("[PROGRAMMER/PROG] No open project. Use prog start <project>.")
            else:
                ok,msg=_prog_write_candidate(active_programmer_project)
                if not ok and isinstance(msg,dict) and msg.get("need_filename"):
                    print(f"[PROGRAMMER/PROG] {msg.get('message')}")
                    print(f"  language={msg.get('language')} layout={msg.get('layout')}")
                    try:
                        chosen=input("Filename: ").strip()
                    except (EOFError,KeyboardInterrupt):
                        chosen=""
                    if not chosen:
                        print("[PROGRAMMER/PROG] write cancelled; pending candidate preserved.")
                    else:
                        ok,msg=_prog_write_candidate(active_programmer_project,chosen)
                        print(f"[PROGRAMMER/PROG] write {'OK' if ok else 'FAILED'}: {msg}")
                else:
                    print(f"[PROGRAMMER/PROG] write {'OK' if ok else 'FAILED'}: {msg}")
            continue
        prog_rewrite=re.match(r"^rewrite(?:\s+(.+))?$",clean_input,re.I|re.S)
        if prog_rewrite:
            if not active_programmer_project:
                print("[PROGRAMMER/PROG] No open project. Use prog start <project>.")
            else:
                instructions=(prog_rewrite.group(1) or "").strip()
                ok,msg=_prog_rewrite_candidate(active_programmer_project,instructions)
                if ok:
                    print(f"[PROGRAMMER/PROG] Rewritten candidate ready for {active_programmer_project}. Review it, then type write to commit.")
                    print(msg)
                else:
                    print(f"[PROGRAMMER/PROG] rewrite FAILED: {msg}")
            continue
        prog_value=re.match(r"^prog\s+(?:value|tokens)(?:\s+([A-Za-z0-9._-]+))?$",clean_input,re.I)
        if prog_value:
            target=_prog_safe_name(prog_value.group(1)) if prog_value.group(1) else active_programmer_project
            if not target:
                print("[PROGRAMMER/PROG] No active project. Use prog value <project>.")
            else:
                ledger=_prog_load_token_ledger(target)
                print(f"[PROGRAMMER/PROG] {target}: processed_tokens={ledger.get('processed_tokens',0)} events={ledger.get('events',0)}")
                print(f"  valuation={json.dumps(ledger.get('valuation',{}),ensure_ascii=False)}")
                print(f"  by_activity={json.dumps(ledger.get('by_activity',{}),ensure_ascii=False)}")
            continue
        prog_comment=re.match(r"^prog\s+comment\s+([A-Za-z0-9._-]+)\s+([A-Za-z0-9._+-]+)\s+(.+)$",clean_input,re.I|re.S)
        if prog_comment:
            target=_prog_safe_name(prog_comment.group(1))
            filetype=prog_comment.group(2)
            body=prog_comment.group(3).strip()
            ok,msg=_prog_add_comment(target,filetype,body)
            if ok:
                _prog_record_text_tokens(target,body,"comment_context",f"comment:{filetype}")
            print(f"[PROGRAMMER/PROG] comment {'saved' if ok else 'FAILED'}: {msg}")
            if ok:
                active_programmer_project=target
                meta=_prog_read_metadata(target)
                if meta: _set_programmer_project_active(target,meta.get("language"),True)
            continue
        prog_comments=re.match(r"^prog\s+comments(?:\s+([A-Za-z0-9._-]+))?$",clean_input,re.I)
        if prog_comments:
            target=_prog_safe_name(prog_comments.group(1)) if prog_comments.group(1) else active_programmer_project
            if not target:
                print("[PROGRAMMER/PROG] No active project. Use prog comments <project>.")
            else:
                body=_prog_read_comments(target,24000)
                print(body.strip() if body.strip() else f"[PROGRAMMER/PROG] No comments recorded for {target}.")
            continue
        if cmd in ("prog prefs","programmer prefs"):
            _ensure_programmer_prefs()
            print(f"[PROGRAMMER/PROG] prefs: {PROGRAMMER_PREFS}")
            try: print(Path(PROGRAMMER_PREFS).read_text(encoding="utf-8",errors="ignore").rstrip())
            except OSError as exc: print(f"[PROGRAMMER/PROG] Could not read prefs: {exc}")
            continue
        prog_active=re.match(r"^prog\s+active\s+([A-Za-z0-9._-]+)$",clean_input,re.I)
        if prog_active:
            target=_prog_safe_name(prog_active.group(1)); meta=_prog_read_metadata(target)
            if not meta:
                print(f"[PROGRAMMER/PROG] No project metadata found for {target}.")
            else:
                ok,msg=_set_programmer_project_active(target,meta.get("language"),True)
                if ok: active_programmer_project=target
                print(f"[PROGRAMMER/PROG] {target}: {msg}")
            continue
        prog_inactive=re.match(r"^prog\s+inactive\s+([A-Za-z0-9._-]+)$",clean_input,re.I)
        if prog_inactive:
            target=_prog_safe_name(prog_inactive.group(1)); meta=_prog_read_metadata(target)
            if not meta:
                print(f"[PROGRAMMER/PROG] No project metadata found for {target}.")
            else:
                ok,msg=_set_programmer_project_active(target,meta.get("language"),False)
                if active_programmer_project==target: active_programmer_project=None
                print(f"[PROGRAMMER/PROG] {target}: {msg}")
            continue
        prog_new=re.match(r"^prog\s+new\s+([A-Za-z0-9._-]+)\s+([A-Za-z0-9._+-]+)$",clean_input,re.I)
        if prog_new:
            active_programmer_project=_prog_safe_name(prog_new.group(1))
            try:
                meta=_prog_scaffold(active_programmer_project,prog_new.group(2))
            except ValueError as exc:
                active_programmer_project=None
                print(f"[PROGRAMMER/PROG] {exc}")
                continue
            ok,state=_prog_start_project(active_programmer_project,False)
            print(f"[PROGRAMMER/PROG] Created and STARTED {active_programmer_project} ({meta.get('language')})")
            for stage,path in _prog_paths(active_programmer_project).items(): print(f"  {stage}: {path}")
            update_gui_chat("SYS",f"Programmer project created/started: {active_programmer_project} ({meta.get('language')})")
            continue
        prog_build=re.match(r"^prog\s+build(?:\s+([A-Za-z0-9._-]+))?$",clean_input,re.I)
        if prog_build:
            target=_prog_safe_name(prog_build.group(1)) if prog_build.group(1) else active_programmer_project
            if not target:
                print("[PROGRAMMER/PROG] No open project. Use prog start <project>.")
                continue
            if active_programmer_project and target!=active_programmer_project:
                print(f"[PROGRAMMER/PROG] {active_programmer_project} is the bound project. Use prog start {target} before building another project.")
                continue
            active_programmer_project=target
            _prog_record_text_tokens(target,clean_input,"build_command","prog build")
            ok,msg=_prog_build(target)
            print(f"[PROGRAMMER/PROG] build {'OK' if ok else 'FAILED'}: {msg}")
            continue
        prog_run=re.match(r"^prog\s+run(?:\s+([A-Za-z0-9._-]+))?$",clean_input,re.I)
        if prog_run:
            target=_prog_safe_name(prog_run.group(1)) if prog_run.group(1) else active_programmer_project
            if not target:
                print("[PROGRAMMER/PROG] No open project. Use prog start <project>.")
                continue
            if active_programmer_project and target!=active_programmer_project:
                print(f"[PROGRAMMER/PROG] {active_programmer_project} is the bound project. Use prog start {target} before running another project.")
                continue
            active_programmer_project=target
            _prog_record_text_tokens(target,clean_input,"run_command","prog run")
            ok,msg=_prog_run(target)
            print(f"[PROGRAMMER/PROG] run {'OK' if ok else 'FAILED'}: {msg}")
            continue
        prog_status=re.match(r"^prog\s+status(?:\s+([A-Za-z0-9._-]+))?$",clean_input,re.I)
        if prog_status:
            target=_prog_safe_name(prog_status.group(1)) if prog_status.group(1) else active_programmer_project
            print(f"[PROGRAMMER/PROG] {'ON' if programmer_mode_enabled else 'OFF'} | active={active_programmer_project or '(none)'}")
            if target:
                meta=_prog_read_metadata(target)
                print(json.dumps(meta,indent=2) if meta else f"No metadata for {target}")
                session=_prog_session_load(target)
                print(f"  session: status={session.get('status')} operation={session.get('last_operation')} progress={session.get('progress')}% label={session.get('progress_label')}")
                print(f"  last_updated: {session.get('last_updated_file') or '(none)'} @ {session.get('last_updated_time') or '(none)'}")
                print(f"  last_error: {session.get('last_error') or 'none'}")
                ledger=_prog_load_token_ledger(target)
                print(f"  token_ledger: processed_tokens={ledger.get('processed_tokens',0)} events={ledger.get('events',0)} valuation={ledger.get('valuation',{})}")
                for stage,path in _prog_paths(target).items():
                    try: files=[x for x in os.listdir(path) if x!="aitech_project.json"]
                    except OSError: files=[]
                    print(f"  {stage}: {files}")
            else:
                print("  projects: "+(", ".join(_prog_list_projects()) if _prog_list_projects() else "(none)"))
            continue

        shorthand=None
        for action in ("configure","compile","build","test","list"):
            m=re.match(rf"^{action}(?:\s+|<)([^>]+)>?$",clean_input,re.I)
            if m:
                shorthand=(action,m.group(1).strip())
                break
        if shorthand:
            action,arg=shorthand
            if not programmer_mode_enabled:
                print("[PROGRAMMER/PROG] Enter prog mode first.")
                continue
            if action=="list":
                ok,msg=_prog_list_code_folder(arg)
                print(msg if ok else f"[PROGRAMMER/PROG] list FAILED: {msg}")
                continue
            if not active_programmer_project:
                print(f"[PROGRAMMER/PROG] No open project for {action}. Use prog start <project>.")
                continue
            if action=="configure":
                ok,msg=_prog_configure_file(active_programmer_project,arg)
            elif action=="compile":
                ok,msg=_prog_compile_file(active_programmer_project,arg)
            elif action=="build":
                ok,msg=_prog_build_file(active_programmer_project,arg)
            else:
                ok,msg=_prog_test_file(active_programmer_project,arg)
            print(f"[PROGRAMMER/PROG] {action} {'OK' if ok else 'FAILED'}: {msg}")
            continue

        # While a project session is RUNNING, ordinary developer text is
        # project-bound by default. This is the key anti-drift rule: the model
        # receives the active project name, exact language, five stage paths,
        # programmer.prefs layout, language-specific Qwen prompt, and comments.
        _prog_reserved={
            "stop","go","o","eb","ec","wake","wake: qwen","be","ce","auto","cnsl","storeit",
            "history","h","?","menu","help","exit","quit","write"
        }
        if programmer_mode_enabled and active_programmer_project and _prog_project_open(active_programmer_project) and cmd not in _prog_reserved and not cmd.startswith(("stan","standard","gui:","spkr ","mic ","eyes ","img ","vid ","qwen:","define:","run:")):
            ok,msg=_prog_generate_request(active_programmer_project,clean_input)
            if ok:
                print(f"[PROGRAMMER/PROG] Applied developer request to bound project {active_programmer_project}.")
                for detail in msg.get("details",[]): print(f"  {detail}")
            else:
                print(f"[PROGRAMMER/PROG] Bound request failed: {msg}")
            continue

        if programmer_mode_enabled and active_programmer_project and not _prog_project_open(active_programmer_project) and cmd not in _prog_reserved and not cmd.startswith("prog "):
            state=_prog_session_load(active_programmer_project)
            print(f"[PROGRAMMER/PROG] Project {active_programmer_project} is {state.get('status')}. Use prog resume {active_programmer_project} before project-directed model work.")
            continue

        if cmd in ("stan","standard","stan on","standard on","stan retry","standard retry"):
            standard_mode_enabled=True
            _persist_standard_mode(True)
            print("[STANDARD/STAN] ON — checking configured dependencies...")
            _stan_dependency_health(offer_install=True)
            update_gui_chat("SYS","STANDARD/STAN enabled/rechecked")
            continue
        if cmd in ("stan off","standard off"):
            standard_mode_enabled=False
            _persist_standard_mode(False)
            standard_disabled_programs.clear()
            print("[STANDARD/STAN] OFF")
            continue
        if cmd in ("stan status","standard status"):
            print(f"[STANDARD/STAN] {'ON' if standard_mode_enabled else 'OFF'}")
            states=_read_standard_dependency_states(_standard_required_programs())
            for info in states.values():
                print(f"  {info['program']}: installed={info['state']}")
            print(f"  image={STANDARD_IMAGE_PROGRAM_CFG} command={'configured' if STANDARD_IMAGE_COMMAND_CFG else 'blank'} endpoint={STANDARD_IMAGE_ENDPOINT_CFG}")
            print(f"  video={STANDARD_VIDEO_PROGRAM_CFG} command={'configured' if STANDARD_VIDEO_COMMAND_CFG else 'blank'} endpoint={STANDARD_VIDEO_ENDPOINT_CFG}")
            print(f"  audio={STANDARD_AUDIO_PROGRAM_CFG} command={'configured' if STANDARD_AUDIO_COMMAND_CFG else 'blank'} endpoint={STANDARD_AUDIO_ENDPOINT_CFG}")
            print(f"  installer={_standard_installer_path()}")
            continue

        if cmd in ["?", "menu", "help"]:
            header_expanded = not header_expanded
            if use_pinned_terminal:
                clear_and_init_ui()
            else:
                print("Commands: storeit, analyze, wake, cnsl, weights rebuild, be, ce, auto, eb, ec, o, stop, go")
                print("Stances: rest, stand, sit, walk, jog, run, sprint")
                print(
                    f"Sensory: TCP {SENSORY_LEFT_EAR_TCP_IP_CFG}:{SENSORY_LEFT_EAR_TCP_PORT_CFG}, "
                    f"UDP {SENSORY_RIGHT_EAR_UDP_IP_CFG}:{SENSORY_RIGHT_EAR_UDP_PORT_CFG}, "
                    f"HTTP {SENSORY_MOUTH_HTTP_IP_CFG}:{SENSORY_MOUTH_HTTP_PORT_CFG}"
                )
                print("Headset emulator: spkr -u/-d inputs | mic -u/-d HTTP output")
            continue

        speed_map = {
            "rest": 1.0,
            "stand": 1.7,
            "sit": 2.0,
            "walk": 2.5,
            "jog": 2.7,
            "run": 2.9,
            "sprint": 3.6,
        }
        if cmd in speed_map:
            idle_speed_multiplier = speed_map[cmd]
            update_gui_chat("SYS", f"Stance: {cmd.upper()} ({idle_speed_multiplier}x)")
            print(
                f"\n[Master Clock] Stance changed to {cmd.upper()}. "
                f"Background rhythm: {idle_speed_multiplier}x."
            )
            continue

        # --- TRAINING MODE, IN THIS TERMINAL ---
        # AItech already switches mode on a short keyword: prog, stan. Training
        # joins that set rather than opening a window. run_training_mode is an
        # ordinary in-process function that prints and prompts, so it runs on the
        # display already in use -- output scrolls above, the input box stays
        # pinned at the bottom, and the user keeps typing where they were.
        #
        # A self-tool with mode = mode queues the same switch, so <aitech
        # tool="train_base"> and typing "train base" arrive at exactly one place.
        _mode_request = None
        if cmd in ("train", "train base", "train_base", "training"):
            _mode_request = "train base"
        elif cmd in ("train knowledge", "train_knowledge", "train k"):
            _mode_request = "train knowledge"
        else:
            try:
                _queued = take_pending_mode_request()
            except Exception:
                _queued = None
            if _queued:
                _mode_request = _queued[0]

        if _mode_request:
            _prev_mode = current_mode
            current_mode = "training"
            mode_history.append("training")
            publish_ai_state("STAGE", "TRAINING")
            publish_ai_state("ACTIVITY", "PROCESSING")
            gui_self_tool_note(f"mode: {_mode_request}")
            print(f"\n[Mode] {_mode_request} — running here in this terminal. "
                  f"Output scrolls above; your input box stays put.")
            print("[Mode] Everything about what and how to train is yours to choose below.\n")
            try:
                if _mode_request == "train knowledge":
                    print("[Mode] Knowledge-model training is owned by the knowledge engine.")
                    print("       Start it from the AItech menu, or run the knowledge engine and")
                    print("       choose training there. Nothing was changed.")
                else:
                    run_training_mode()
            except SystemExit as exc:
                # Training exits the process on failure. In chat that would end
                # the session, so it is caught and reported instead.
                print(f"\n[Mode] Training ended early (exit {exc.code}). Returning to chat.")
            except KeyboardInterrupt:
                print("\n[Mode] Training interrupted. Returning to chat.")
            except Exception as exc:
                print(f"\n[Mode] Training failed: {type(exc).__name__}: {exc}")
            current_mode = _prev_mode
            mode_history.append(_prev_mode)
            publish_ai_state("STAGE", "CHAT")
            publish_ai_state("ACTIVITY", "WAITING")
            publish_ai_behavior(current_mode, getattr(ponder_thread, "wake_mode", False))
            gui_self_tool_note(f"mode: returned to {_prev_mode}")
            print("\n[Mode] Back in chat.")
            try:
                _move_to_scroll()
            except Exception:
                pass
            continue

        # --- GUI TELEMETRY / EXPANSION COMMANDS ---
        # `gui: telemetry` is the historical toggle used by the Swing/textart HUD.
        # `gui: on` / `gui: hud` explicitly enable it and `gui: off` disables it,
        # which avoids an "off" command accidentally turning telemetry back on.
        if cmd.startswith("gui:"):
            target = cmd[4:].strip()
            if target == "telemetry":
                gui_telemetry_active = not gui_telemetry_active
            elif target in ("selftools", "self-tools", "tools"):
                # A pane rather than a window: the GUI already scrolls between
                # panes with the arrow keys, so a new view belongs there.
                gui_selftools_active = not gui_selftools_active
                print(f"\n[System] Self-tools pane "
                      f"{'shown' if gui_selftools_active else 'hidden'}. "
                      f"Arrow keys scroll between panes.")
            elif target in ["on", "hud"]:
                gui_telemetry_active = True
            elif target == "off":
                gui_telemetry_active = False
            else:
                print("\n[System] Unknown GUI command. Try 'gui: telemetry', "
                      "'gui: selftools', 'gui: on', or 'gui: off'.")
                continue

            state_str = "ONLINE" if gui_telemetry_active else "OFFLINE"
            print(f"\n[System] GUI Telemetry HUD is now {state_str}.")
            print("         Click into the GUI window and use the Left/Right Arrow keys to cycle views.")
            update_gui_chat("SYS", f"Telemetry HUD {state_str}")

            # Force an immediate textart refresh so the telemetry view appears or
            # disappears without waiting for the next cognition/ponder update.
            update_gui_stats(
                gui_progress_value,
                gui_progress_label,
                f"Context: {context_size} | Si:{silence_points} Ne:{neutral_points} Sp:{speak_points}"
            )
            continue

        # --- OPTIONAL HEADSET EMULATOR DAEMON CONTROLS ---
        if cmd in ("spkr -u", "spkr -d", "mic -u", "mic -d"):
            if cmd == "spkr -u":
                if headset_input_daemon is not None and headset_input_daemon.is_alive():
                    print("\n[Headset] STT input daemon is already UP.")
                else:
                    headset_input_daemon = HeadsetInputDaemon(
                        HEADSET_EMULATOR_TCP_IP_CFG, HEADSET_EMULATOR_TCP_PORT_CFG,
                        HEADSET_EMULATOR_UDP_IP_CFG, HEADSET_EMULATOR_UDP_PORT_CFG,
                    )
                    headset_input_daemon.start()
                    print(
                        f"\n[Headset] STT inputs UP: TCP {HEADSET_EMULATOR_TCP_IP_CFG}:{HEADSET_EMULATOR_TCP_PORT_CFG} | "
                        f"UDP {HEADSET_EMULATOR_UDP_IP_CFG}:{HEADSET_EMULATOR_UDP_PORT_CFG}"
                    )
            elif cmd == "spkr -d":
                if headset_input_daemon is not None:
                    headset_input_daemon.stop()
                    headset_input_daemon = None
                print("\n[Headset] STT input daemon DOWN.")
            elif cmd == "mic -u":
                if headset_output_daemon is not None and headset_output_daemon.is_alive():
                    print("\n[Headset] TTS HTTP output daemon is already UP.")
                else:
                    headset_output_daemon = HeadsetOutputDaemon(
                        HEADSET_EMULATOR_HTTP_OUTPUT_IP_CFG,
                        HEADSET_EMULATOR_HTTP_OUTPUT_PORT_CFG,
                    )
                    headset_output_daemon.start()
                    print(
                        f"\n[Headset] TTS output UP: http://{HEADSET_EMULATOR_HTTP_OUTPUT_IP_CFG}:"
                        f"{HEADSET_EMULATOR_HTTP_OUTPUT_PORT_CFG}/output"
                    )
            elif cmd == "mic -d":
                if headset_output_daemon is not None:
                    headset_output_daemon.stop()
                    headset_output_daemon = None
                print("\n[Headset] TTS HTTP output daemon DOWN.")
            continue

        # --- EXPERIMENTAL VISUAL / VIDEO DAEMON CONTROLS ---
        if cmd in ("eyes -u", "eyes -d", "img -u", "img -d", "vid -u", "vid -d"):
            if cmd == "eyes -u":
                if vision_input_daemon is not None and vision_input_daemon.is_alive():
                    print("\n[Vision] EXPERIMENTAL image input daemon is already UP.")
                else:
                    vision_input_daemon = VisionInputDaemon(
                        VISION_LEFT_IMAGE_TCP_IP_CFG, VISION_LEFT_IMAGE_TCP_PORT_CFG,
                        VISION_RIGHT_IMAGE_UDP_IP_CFG, VISION_RIGHT_IMAGE_UDP_PORT_CFG,
                    )
                    vision_input_daemon.start()
                    print(f"\n[Vision] EXPERIMENTAL image inputs UP: TCP {VISION_LEFT_IMAGE_TCP_IP_CFG}:{VISION_LEFT_IMAGE_TCP_PORT_CFG} | UDP {VISION_RIGHT_IMAGE_UDP_IP_CFG}:{VISION_RIGHT_IMAGE_UDP_PORT_CFG}")
            elif cmd == "eyes -d":
                if vision_input_daemon is not None:
                    vision_input_daemon.stop(); vision_input_daemon = None
                print("\n[Vision] EXPERIMENTAL image inputs DOWN.")
            elif cmd == "img -u":
                if vision_output_daemon is not None and vision_output_daemon.is_alive():
                    print("\n[Vision] EXPERIMENTAL image output daemon is already UP.")
                else:
                    vision_output_daemon = VisionOutputDaemon(
                        VISION_IMAGE_OUTPUT_TCP_IP_CFG, VISION_IMAGE_OUTPUT_TCP_PORT_CFG,
                        VISION_IMAGE_OUTPUT_UDP_IP_CFG, VISION_IMAGE_OUTPUT_UDP_PORT_CFG,
                    )
                    vision_output_daemon.start()
                    print(f"\n[Vision] EXPERIMENTAL image outputs UP: TCP {VISION_IMAGE_OUTPUT_TCP_IP_CFG}:{VISION_IMAGE_OUTPUT_TCP_PORT_CFG} | UDP {VISION_IMAGE_OUTPUT_UDP_IP_CFG}:{VISION_IMAGE_OUTPUT_UDP_PORT_CFG}")
            elif cmd == "img -d":
                if vision_output_daemon is not None:
                    vision_output_daemon.stop(); vision_output_daemon = None
                print("\n[Vision] EXPERIMENTAL image outputs DOWN.")
            elif cmd == "vid -u":
                if video_transcription_daemon is not None and video_transcription_daemon.is_alive():
                    print("\n[Vision] EXPERIMENTAL video transcription daemon is already UP.")
                else:
                    video_transcription_daemon = VideoTranscriptionDaemon(VISION_VIDEO_HTTP_IP_CFG, VISION_VIDEO_HTTP_PORT_CFG)
                    video_transcription_daemon.start()
                    print(f"\n[Vision] EXPERIMENTAL video transcription UP: http://{VISION_VIDEO_HTTP_IP_CFG}:{VISION_VIDEO_HTTP_PORT_CFG}/transcribe")
            elif cmd == "vid -d":
                if video_transcription_daemon is not None:
                    video_transcription_daemon.stop(); video_transcription_daemon = None
                print("\n[Vision] EXPERIMENTAL video transcription DOWN.")
            continue

        # --- CPU MANUAL CLUTCH CONTROLS (-d diagnostics and inline patching) ---
        if cmd == "-d":
            print("\n[CPU CLUTCH] Diagnostic Override Engaged.")
            print("    [Original Tokens]  |  [Attempted Definitions]")
            print("    ---------------------------------------------")
            print("    [ 0x20 ]           |  [ space ]")
            print("    [ 0x61 ]           |  [ a ]")
            print("    [ 0x2C ]           |  [ ? ]  <-- UNKNOWN (u cup)")
            print("    [ 0x20 ]           |  [ space ]")
            print("\n    Awaiting manual translation. Type '- [name] - -' to patch the unknown symbol.")
            continue

        patch_match = re.match(r'^-\s+([a-zA-Z0-9_]+)\s+-\s+-$', cmd)
        if patch_match:
            char_name = patch_match.group(1)
            gpu_chars = os.path.join(GPU_DIR, "characters.txt")
            cpu_ledger = os.path.join(CPU_DIR, "kqkkqq.txt")
            timestamp = time.strftime('%Y-%m-%dT%H:%M:%S')
        
            # Hardcoding the comma hex to resolve the diagnostic mock
            hex_code = "0x2C"
            symbol = ","
        
            # Write the exact structure to the GPU file
            with open(gpu_chars, "a", encoding="utf-8") as f:
                f.write(f"[{hex_code}][{symbol}][{char_name}][{timestamp}][1]\n")
            
            with open(cpu_ledger, "a", encoding="utf-8") as f:
                f.write(f"[{timestamp}] MANUAL CLUTCH: inline patch applied -> {char_name}\n")
            
            print(f"\n[GPU Renderer] Translation locked: '{char_name}' permanently mapped to {hex_code}.")
            print("[CPU Transmission] Clutch engaged. Processing resumed.")
            update_gui_chat("SYS", f"Manual Patch: {hex_code} -> {char_name}")
            continue
    
        # Generation Commands:
        gen_commands = ["generate image", "generate audio", "generate video"]
        is_gen_cmd = any(g in cmd for g in gen_commands)

        # WAKE is transient and may be suspended by ordinary user input.
        # BE/CE/AUTO/WAKE:QWEN are sustained modal states and must survive that same input.
        if (
            ponder_thread.wake_mode
            and current_mode not in ["be", "ce", "auto", "wake:qwen"]
            and cmd not in ["wake", "cnsl"]
            and not is_gen_cmd
        ):
            ponder_thread.wake_mode = False
            print("[Analysis Engine] Wake mode suspended by user input.")

        if not clean_input: 
            if speak_points > 0:
                speak_points -= 1; save_state()
                print(f"[Speak Bank] Consumed 1 Point. AI Speaking Out of Turn! (Remaining: {speak_points})")
                clean_input = "[Continue Speaking]"
            else: continue

        if cmd in ["exit", "save", "quit"]: 
            print("\n[System] Saving neural weights & economy registries...")
            model.save_pretrained(MODEL_PATH); tokenizer.save_pretrained(MODEL_PATH); save_state()
            print("[System] Saved successfully. Goodbye.")
            break

        if cmd == "weights rebuild":
            print(rebuild_memory_weights())
            continue

        # ── GODDESS MEMORY COMMANDS ──────────────────────────────────────────────
        if cmd.startswith("reclass "):
            # Syntax:
            #   reclass definitions.txt -> almanac.txt :: cheesecake is a dessert ...
            m = re.match(r'^reclass\s+([^\s]+)\s*->\s*([^\s]+)\s*::\s*(.+)$', user_input, re.I | re.S)
            if not m:
                print("Usage: reclass source.txt -> destination.txt :: text")
                continue

            src_name, dst_name, payload = m.groups()

            def resolve_memory_name(name):
                candidates = {
                    os.path.basename(spec["path"]): spec["path"]
                    for spec in GODDESS_MEMORY_FILES
                }
                candidates.update({
                    os.path.basename(AMDREAM_TXT): AMDREAM_TXT,
                    os.path.basename(IMAGES_TXT): IMAGES_TXT,
                    os.path.basename(AUDIO_TXT): AUDIO_TXT,
                    os.path.basename(VIDEO_TXT): VIDEO_TXT,
                    os.path.basename(TEXT_LOG_TXT): TEXT_LOG_TXT,
                    os.path.basename(TRASH_XTX): TRASH_XTX,
                })
                return candidates.get(name)

            src_path = resolve_memory_name(src_name)
            dst_path = resolve_memory_name(dst_name)

            if not src_path or not dst_path:
                print("[Memory] Unknown semantic memory filename.")
                continue

            reason = (
                f"manual post-training reclassification: content is now understood to fit "
                f"{dst_name} better than {src_name}"
            )
            print(reclassify_memory_entry(src_path, dst_path, payload, reason, duplicate=True))
            continue

        if cmd == "memory status":
            print("\n[Goddess Memory Registry]")
            for item in memory_manifest:
                if item.get("loaded"):
                    print(f"  {item['role']:<22} {item['loaded_chars']:>6}/{item['source_chars']:<6} chars | {item['path']}")
                else:
                    print(f"  {item.get('role','UNKNOWN'):<22} unavailable | {item.get('error','unknown error')}")
            continue

        if cmd == "memory reload":
            session_history, memory_manifest = load_goddess_memory_context(
                total_budget=max(12000, min(48000, context_size * 8))
            )
            print(f"[Goddess Memory] Reloaded {sum(1 for m in memory_manifest if m.get('loaded'))} files.")
            continue

        memory_show = re.match(r'^memory show\s+([a-z0-9_ -]+)$', cmd)
        if memory_show:
            requested = memory_show.group(1).strip().replace(" ", "_").upper()
            spec = next((s for s in GODDESS_MEMORY_FILES
                         if s["role"] == requested or os.path.splitext(os.path.basename(s["path"]))[0].upper() == requested), None)
            if spec and os.path.exists(spec["path"]):
                sem = memory_semantics(spec["path"])
                content = read_memory_file(
                    spec["path"],
                    what=f"{spec['role']} requested by user",
                    why=sem.get("purpose", "user requested this named memory file")
                )
                print(f"\n[{spec['role']} | {spec['path']}]\n{_tail_text(content, spec['max_chars'])}")
            else:
                print(f"[Goddess Memory] Unknown role or file: {requested}")
            continue

        # --- GODDESS TO QWEN OUTBOUND BRIDGE ---
        if cmd.startswith("qwen:"):
            qwen_query = clean_input[5:].strip()
            sys.stdout.write(f"\n[Goddess -> Qwen] Transmitting over port 11434...\n")
            sys.stdout.flush()
            update_gui_chat("SYS", f"Pinging Qwen: {qwen_query}")
        
            # Fire the HTTP request to Qwen
            qwen_reply = ping_qwen(qwen_query, explicit=True)
        
            # Display the result
            print(f"[Qwen -> Goddess]: {qwen_reply}")
            update_gui_chat("QWEN", qwen_reply)
        
            # Inject the exchange into her PyTorch active memory so she learns from him!
            interaction_log = f"\n[{time.strftime('%Y-%m-%dT%H:%M:%S')}] Goddess queried Qwen: {qwen_query}\nQwen replied: {qwen_reply}\n"
            session_history += interaction_log
            mark_wake_consolidation_if_needed()
            append_memory_file(CHAT_LOG, interaction_log, what="chronological interaction event", why="journal.txt owns chronological interactions and provenance")
            continue
        
        # --- DEFINITION REWARD TRIGGER ---
        if cmd.startswith("define:"):
            # Expected format: define: word - definition
            parts = clean_input[7:].split("-", 1)
            if len(parts) == 2:
                word = parts[0].strip()
                definition = parts[1].strip()
                save_definition(word, definition)
            else:
                print("[System] Format error. Use: define: [word] - [definition]")
            continue

        # --- MANUAL PLUGIN TRIGGER ---
        if cmd.startswith("run:"):
            parts = clean_input[4:].strip().split(maxsplit=1)
            if parts:
                p_name = parts[0]
                p_args = parts[1] if len(parts) > 1 else ""
                res = execute_plugin(p_name, p_args)
            
                print(f"\n[Plugin Result]\n{res}\n")
            
                interaction_log = f"\n[{time.strftime('%Y-%m-%dT%H:%M:%S')}] User manually executed plugin '{p_name}'. Result:\n{res}\n"
                session_history += interaction_log
                mark_wake_consolidation_if_needed()
                append_memory_file(CHAT_LOG, interaction_log, what="chronological interaction event", why="journal.txt owns chronological interactions and provenance")
            else:
                print("[System] Format error. Use: run: [plugin_name] [optional_args]")
            continue

        if cmd == "wake: qwen":
            current_mode = "wake: qwen"
            mode_history.append("wake: qwen")
            ponder_thread.wake_mode = True
            publish_ai_behavior(current_mode, True)
            last_activity_time = 0
            update_gui_stats(100, "INCEPTION MODE", f"Resources: {resource_multiplier * 2.0:.3f}x | Qwen Conversational Loop")
            update_gui_chat("SYS", "WAKE: QWEN activated.")
            print("[Analysis Engine] Inception Loop Activated. Subconscious conversational bridging to Qwen is online.")
            continue

        # --- MODAL OPERATING COMMANDS ---
        # BE = sustained active pondering + 2x resource layer + autonomous generation.
        if cmd == "be":
            current_mode = "be"
            mode_history.append("be")
            ponder_thread.wake_mode = True
            publish_ai_behavior(current_mode, True)
            update_gui_stats(
                int(ponder_thread.interest * 100),
                "BE MODE",
                f"Resources: {resource_multiplier * 2.0:.3f}x | Auto-generation enabled"
            )
            update_gui_chat("SYS", "BE MODE activated: sustained pondering, doubled resources, autonomous generation.")
            print("[System] BE MODE activated. Resources doubled. Auto-generation enabled. State sustained.")
            continue

        # CE = COMPLETE / CHAT ENGINE. The same sustained state as BE -- same
        # continuous pondering, same doubled resource layer, same autonomous
        # generation, same entropy contract -- with the chat-compatibility layer
        # switched on: each autonomous turn is assembled from the interpretation
        # scaffold, input registers, cache state, self-source reference and any
        # dropped-source notebook, the way a user-facing turn is assembled.
        #
        # BE is the basic form and stays exactly as it was; CE is the complete
        # form. They are two modes because they answer differently, not because
        # one is spelled two ways: 'be' for basic training inputs and responses,
        # 'ce' when the engine should behave as a chat-compatible whole.
        if cmd == "ce":
            current_mode = "ce"
            mode_history.append("ce")
            ponder_thread.wake_mode = True
            publish_ai_behavior(current_mode, True)
            update_gui_stats(
                int(ponder_thread.interest * 100),
                "CE MODE",
                f"Resources: {resource_multiplier * 2.0:.3f}x | Chat-compatible generation"
            )
            update_gui_chat("SYS", "CE MODE activated: sustained pondering with the full chat-compatibility context.")
            print("[System] CE MODE activated. Resources doubled. Complete chat-compatible engine online.")
            continue

        if cmd == "auto":
            current_mode = "auto"
            mode_history.append("auto")
            ponder_thread.wake_mode = True
            publish_ai_behavior(current_mode, True)
            update_gui_stats(
                int(ponder_thread.interest * 100),
                "AUTO MODE",
                f"Resources: {resource_multiplier * 2.0:.3f}x | Self-imposed generation online"
            )
            update_gui_chat("SYS", "AUTO MODE activated.")
            print("[System] AUTO MODE activated. Self-imposed generation online.")
            continue

        # 'eb' and 'ec' are the same walk-back gesture, one per mode: each mode
        # keyword reversed is its exit. They are listed together rather than
        # aliased, because BE and CE are different modes and a user who learned
        # one should find its own exit where they expect it.
        if cmd in ("eb", "ec"):
            if len(mode_history) > 1:
                mode_history.pop()
                current_mode = mode_history[-1]
                ponder_thread.wake_mode = current_mode in ["be", "ce", "auto"]
                print(f"[System] Mode reverted. Now in: {current_mode.upper()} mode.")
            else:
                print("[System] Already at root mode (NORMAL).")
            continue

        if cmd == "o":
            current_mode = "normal"
            mode_history = ["normal"]
            publish_ai_behavior("normal", False)
            programmer_mode_enabled = False
            active_programmer_project = None
            ponder_thread.wake_mode = False
            auto_timer_end = 0.0
            update_gui_stats(0, "IDLE", "Mode: NORMAL")
            update_gui_chat("SYS", "Returned to NORMAL mode.")
            print("[System] Graceful exit. Sustained return to normal You: prompt.")
            continue

        if cmd in ["esc", "escape"]:
            if current_mode == "wake: qwen":
                # Pop the inception loop off the history stack
                if len(mode_history) > 1:
                    mode_history.pop()
                    current_mode = mode_history[-1]
                else:
                    current_mode = "normal"
                    mode_history = ["normal"]
            
                # Re-evaluate if the previous mode keeps the wake engine alive
                ponder_thread.wake_mode = current_mode in ["be", "ce", "auto"]
            
                update_gui_chat("SYS", f"Exited loop. Returned to {current_mode.upper()}.")
                print(f"\n[System] Exited Inception Loop. State safely reverted to: {current_mode.upper()} mode.")
            else:
                print("\n[System] The Inception Loop is not active. Use 'eb' to step back from other modes, or 'o' to return to normal.")
            continue    

        if cmd == "stop":
            is_ponder_paused = True
            developer_flow_paused = True
            update_gui_chat("SYS", "Developer STOP: pondering, automated archivist, and autonomous Qwen flow paused; explicit PROG work remains available.")
            print("[Analysis Engine] DEVELOPER FREEZE: ponder + automated archivist + autonomous Qwen PAUSED. PROG remains developer-controlled. Use 'go' to resume.")
            continue

        if cmd == "go":
            is_ponder_paused = False
            developer_flow_paused = False
            update_gui_chat("SYS", "Developer GO: suspended automated cognition resumed.")
            print("[Analysis Engine] GO: pondering, archivist, and autonomous Qwen flow RESUMED from preserved state.")
            continue

        # "m N" gives AUTO a duration in minutes. If AUTO is already active,
        # expiration returns through mode_history instead of discarding prior state.
        m_match = re.match(r'^m\s+(\d+)$', cmd)
        if m_match:
            duration_mins = int(m_match.group(1))
            auto_timer_end = time.time() + (duration_mins * 60)
            print(f"[System] Auto timer set for {duration_mins} minute(s).")
            continue

        # Point/resource choices modify the base multiplier. BE/AUTO then applies
        # its separate 2x layer to this value.
        if cmd in ["n", "-y"]:
            no_points += 1 if cmd == "n" else 0
            yes_points -= 1 if cmd == "-y" else 0
            resource_multiplier = max(0.1, resource_multiplier - 0.017)
            save_state()
            print(f"[Resource Bank] Allocation decreased by 1.7%. Current Multiplier: {resource_multiplier:.3f}x")
            continue

        if cmd in ["y", "-n"]:
            yes_points += 1 if cmd == "y" else 0
            no_points -= 1 if cmd == "-n" else 0
            resource_multiplier += 0.017
            save_state()
            print(f"[Resource Bank] Allocation increased by 1.7%. Current Multiplier: {resource_multiplier:.3f}x")
            continue

        # --- MANUAL CONTEXT CONSOLIDATION ---
        # Unlike the automatic Wake pass, user-invoked CNSL may process a much
        # larger active history and uses larger training chunks.
        if cmd == "cnsl":
            print(cnsl(reason="manual"))
            continue

        # --- WAKE COMMAND ---
        if cmd == "wake":
            mark_wake_consolidation_if_needed()
            ponder_thread.wake_mode = True
            last_activity_time = 0
            print("[Analysis Engine] Wake mode activated. Continuous background processing started.")
            continue
        
        # --- OPTION 3: WAKE STATE SENSORY REQUESTS ---
        if ponder_thread.wake_mode:
            if "generate image" in cmd:
                print("\n[Analysis Engine] Wake mode visual requested. Rendering mathematical dream state...")
                ponder_thread.generate_dream_image()
                last_activity_time = 0; continue
            if "generate audio" in cmd:
                print("\n[Analysis Engine] Wake mode auditory requested. Synthesizing mathematical soundscape...")
                ponder_thread.generate_dream_audio()
                last_activity_time = 0; continue
            if "generate video" in cmd:
                print("\n[Analysis Engine] Wake mode video requested. Rendering mathematical animation...")
                ponder_thread.generate_dream_video()
                last_activity_time = 0; continue

        # --- INTENTIONAL TRANCE COMMAND ---
        analyze_match = re.match(r'^analyze(?:\s+(\d+))?$', cmd)
        if analyze_match:
            duration = int(analyze_match.group(1)) if analyze_match.group(1) else 30
            print(f"\n[Analysis Engine] Initiating Deep Hyper-Ponder for {duration} seconds (4x Compute Limits)...")
            ponder_thread.is_pondering = True 
            start_t = time.time(); cycles = 0
        
            while time.time() - start_t < duration:
                ponder_thread.do_ponder(multiplier=4)
                if random.random() < 0.6: ponder_thread.do_memory_defrag(multiplier=4)
                cycles += 1; time.sleep(1) 
            
            print(f"\n[Analysis Engine] Hyper-Ponder complete. Executed {cycles} deep cycles.")
            ponder_thread.is_pondering = False
            last_activity_time = time.time()
            continue

        if cmd == "storeit":
            print("\n[Consolidation Engine] Gathering collective findings across all logs...")
            collective_data = f"[COLLECTIVE ARCHIVE | TIMESTAMP: {time.strftime('%Y-%m-%dT%H:%M:%S')}]\n\n"
        
            log_files = ([spec["path"] for spec in GODDESS_MEMORY_FILES]
                         + [THEORY_TXT, AMDREAM_TXT, IMAGES_TXT, AUDIO_TXT, VIDEO_TXT, TRASH_XTX])
            for fpath in log_files:
                if os.path.exists(fpath):
                    with open(fpath, "r", encoding="utf-8", errors="ignore") as f:
                        content = f.read().strip()
                        if content: collective_data += f"--- SOURCE: {os.path.basename(fpath)} ---\n{content}\n\n"

            name_prompt = session_history[-1500:] + "\nUser: Based on the topics we have been discussing, generate a single, short, alphanumeric word to use as a filename for this archive.\nAssistant: "
            clean_name = ""; attempts = 0
        
            while len(clean_name) <= 5 and attempts < 10:
                n_inputs = tokenizer(name_prompt, return_tensors="pt").to(device)
                model.eval()
                with torch.no_grad():
                    n_outputs = model.generate(**n_inputs, max_new_tokens=15, do_sample=True, temperature=0.7 + (attempts * 0.1))
                raw_name = tokenizer.decode(n_outputs[0][n_inputs['input_ids'].shape[1]:], skip_special_tokens=True).strip()
                clean_name = re.sub(r'[^a-zA-Z0-9_]', '', raw_name); attempts += 1

            if len(clean_name) <= 5: clean_name = f"archive_{int(time.time())}"
            
            filename = f"{clean_name}.txt"
            train_path = os.path.join(TRAIN_DIR, filename)
            mem_path = os.path.join(MEMORY_DIR, filename)

            with open(train_path, "w", encoding="utf-8") as f: f.write(collective_data)
            with open(mem_path, "w", encoding="utf-8") as f: f.write(collective_data)

            print(f"Assistant: {clean_name}")
            print(f"\n[Consolidation Engine] Knowledge combined and saved as '{filename}'.")
            update_gui_chat("SYS", f"Archive Generated: {filename}") # Placed right after it saves the files
            print(f"  -> Training Directory: {train_path}")
            print(f"  -> Memory Directory: {mem_path}")
        
            interaction_log = f"\n[{time.strftime('%Y-%m-%dT%H:%M:%S')}] User: storeit\nAssistant: [Archive Generated: {filename}] {clean_name}\n"
            session_history += interaction_log
            mark_wake_consolidation_if_needed()
            append_memory_file(CHAT_LOG, interaction_log, what="chronological interaction event", why="journal.txt owns chronological interactions and provenance")
            continue
    
        neg_c_match = re.match(r'^-c(?:\s+(\d+))?$', cmd)
        if neg_c_match:
            val = int(neg_c_match.group(1)) if neg_c_match.group(1) else 1
            thought_seconds += val; save_state()
            print(f"[Temporal Bank] +{val} Thought Second(s) (Total: {thought_seconds})")
            continue

        theory_iterations = 0
        is_c_command = False
        c_match = re.match(r'^(c|continue)\s+(\d+)$', cmd)
        if c_match:
            theory_iterations = int(c_match.group(2))
            is_c_command = True
            if not last_prompt:
                print("[Theory Engine] No prior prompt to continue processing."); continue
            processed_input = last_prompt
        else:
            processed_input = clean_input
            if thought_seconds > 0:
                thought_seconds -= 1; save_state()
                theory_iterations = 1
                print(f"[Temporal Bank] AI consumed 1 On-Demand Thought Second (Remaining: {thought_seconds})")
    
        forget_handled, session_history, forget_message = process_forget_command(
            processed_input, last_response, session_history
        )
        if forget_handled:
            print(forget_message)
            update_gui_chat("SYS", forget_message)
            continue

        generated_media_path = maybe_route_media_generation(processed_input)
        if generated_media_path:
            print(f"[Media Router] Generated via {'STANDARD/STAN' if standard_mode_enabled else 'native AItech'}: {generated_media_path}")
            update_gui_chat("AI", f"Generated media: {generated_media_path}")
            try: auto_open_media(generated_media_path, is_audio=generated_media_path.lower().endswith((".wav",".mp3",".flac",".ogg")))
            except Exception: pass
            interaction_log=(f"\n[{time.strftime('%Y-%m-%dT%H:%M:%S')}] User: {processed_input}\n" f"Assistant: Generated media file: {generated_media_path}\n")
            session_history += interaction_log; mark_wake_consolidation_if_needed(); append_memory_file(CHAT_LOG, interaction_log, what="media generation request", why="journal.txt owns chronological interactions and provenance")
            continue

        def refresh_economy_gui():
            update_gui_stats(0, "IDLE", f"context: {context_size} | Si:{silence_points} Ne:{neutral_points} Sp:{speak_points}")
    
        if cmd == "point":
            silence_points += 1; neutral_points += 1.0; speak_points += 1; no_points += 1; yes_points += 1; hm_points += 1; thought_seconds += 1; save_state()
            print(f"[Global Buff] +1 to ALL categories! (Si:{silence_points} Ne:{neutral_points} Sp:{speak_points} Hm:{hm_points} Th:{thought_seconds})")
            continue
        elif cmd in ["sp", "speak"]: speak_points += 1; save_state(); print(f"[Speak Bank] +1 (Total: {speak_points})"); continue
        elif cmd in ["si", "silence"]: silence_points += 1; save_state(); print(f"[Silence Bank] +1 (Total: {silence_points})"); continue
        elif cmd in ["ma", "maybe"]: neutral_points += 0.5; save_state(); print(f"[Neutral Bank] +0.5 (Total: {neutral_points})"); continue
        elif cmd in ["ne", "neutral"]: neutral_points += 1.0; save_state(); print(f"[Neutral Bank] +1.0 (Total: {neutral_points})"); continue
        elif cmd == "n": no_points += 1; save_state(); print(f"[No Bank] +1 (Total: {no_points})"); continue
        elif cmd == "-n": no_points -= 1; save_state(); print(f"[No Bank] -1 (Total: {no_points})"); continue
        elif cmd == "y": yes_points += 1; save_state(); print(f"[Yes Bank] +1 (Total: {yes_points})"); continue
        elif cmd == "-y": yes_points -= 1; save_state(); print(f"[Yes Bank] -1 (Total: {yes_points})"); continue
        elif cmd == "hm": hm_points += 1; save_state(); print(f"[Hm Bank] +1 (Total: {hm_points})"); continue
        elif cmd == "-hm": hm_points -= 1; save_state(); print(f"[Hm Bank] -1 (Total: {hm_points})"); continue
    
        drift = 0
        for val in [yes_points, no_points, hm_points]:
            if val > 19: drift += 1
            elif val < -19: drift -= 1
        if drift != 0:
            context_size = max(50, min(MODEL_CONTEXT_TOKENS, context_size + drift)); save_state()
            print(f"[System Engine] Passive context window drift: {drift} -> New Size: {context_size}")
            # Refresh stats panel after economy changes
            refresh_economy_gui()
            update_gui_stats(0, "IDLE", f"Context: {context_size} | Si:{silence_points} Ne:{neutral_points} Sp:{speak_points}")

        if cmd in ["correct", "correct silence"] and not is_c_command:
            is_silence = (cmd == "correct silence")
            if is_silence: silence_points += 1
            if not last_prompt:
                print("[Feedback Engine] No prior turn available."); continue
            current_score = confidence_map.get(last_prompt, 0)
            new_score = min(100, current_score + 1)
            confidence_map[last_prompt] = new_score; save_state()
            print(f"[Feedback Engine] Marked {cmd.upper()}! Query: '{last_prompt}' | Score: {new_score}/100")
            model.train()
            t_resp = "<|endoftext|>" if is_silence else f"{last_response}<|endoftext|>"
            train_text = f"User: {last_prompt}\nAssistant: {t_resp}"
            train_inputs = tokenizer(train_text, return_tensors="pt", truncation=True, max_length=1536).to(device)
            optimizer.zero_grad()
            loss = model(input_ids=train_inputs["input_ids"], attention_mask=train_inputs["attention_mask"], labels=train_inputs["input_ids"].clone()).loss
            scaled_loss = loss * (1.0 + (new_score / 10.0))
            scaled_loss.backward(); optimizer.step()
            print(f"[Reinforcement] Synapses adjusted | Scaled Loss: {scaled_loss.item():.4f}")
            continue

        said_match = re.match(r'^"?said"?\.\.\.\s*(.*)', processed_input, re.IGNORECASE)
        if said_match: processed_input = f'Someone might have said this: "{said_match.group(1).strip()}"'
    
        # --- DROPPED-SOURCE RECALL ---
        # If this message refers to something the user dropped, bring back what
        # was actually made of it: the quoted-source header and the reading so
        # far. This is why the (memory) file exists -- so the answer can cite.
        try:
            _recalled = recall_dropped_source(processed_input)
        except Exception:
            _recalled = ""
        if _recalled:
            processed_input += _recalled

        ####################################
        # -- Memory Controller Trigger --  #
        memory_controller(processed_input) #
        # -------------------------------  #
        ####################################

        # --- OPTION 1: NORMAL STATE SENSORY REQUESTS (Hidden Directives) ---
        if not ponder_thread.wake_mode:
            if "generate image" in cmd:
                processed_input += "\n[System Directive: Output a raw pixel grid using IMAGE_START [GRID:4x4] [R,G,B]... IMAGE_END]"
            elif "generate audio" in cmd:
                processed_input += "\n[System Directive: Output a raw array of sound frequencies using AUDIO_START [Hz, Hz, Hz...] AUDIO_END]"
            elif "generate video" in cmd:
                processed_input += "\n[System Directive: Output raw video frames using VIDEO_START [FRAMES:4] [R,G,B]... VIDEO_END]"
            elif "generate text" in cmd: 
                processed_input += "\n[System Directive: Output a structured text data block using TEXT_BLOCK_START ... TEXT_BLOCK_END]"

        current_score = confidence_map.get(processed_input, 0)
        doubt_factor = (current_score / 100.0) * 0.5
        eos_ratio = sum(eos_history) / len(eos_history) if len(eos_history) > 0 else 0.0
        min_tokens = 1 if (eos_ratio > 0.5 or current_score > 0) else 0
        dynamic_temp = min(1.5, 0.7 + doubt_factor)
        dynamic_rep_penalty = 1.2 + (doubt_factor * 0.5)

        model.eval()

        theory_injection = ""
        if theory_iterations > 0:
            print(f"\n[Theory Engine] Running {theory_iterations} iterations of subconscious processing...")
            session_words = set()
            for i in range(theory_iterations):
                t_prompt = session_history + f"User: {processed_input}\nAssistant:"
                if len(t_prompt) > context_size: t_prompt = t_prompt[-context_size:]
                t_inputs = tokenizer(t_prompt, return_tensors="pt").to(device)
                with torch.no_grad():
                    t_outputs = model.generate(**t_inputs, max_new_tokens=40, pad_token_id=tokenizer.eos_token_id, do_sample=True, temperature=dynamic_temp+0.2)
                t_resp = tokenizer.decode(t_outputs[0][t_inputs['input_ids'].shape[1]:], skip_special_tokens=True).strip()
            
                words = re.findall(r'\b[a-zA-Z]{3,}\b', t_resp.lower())
                for w in words:
                    theory_weights[w] = theory_weights.get(w, 0) + 1
                    session_words.add(w)
        
            save_theory()
            if session_words:
                top_session = sorted(list(session_words), key=lambda w: theory_weights.get(w, 0), reverse=True)[:5]
                if top_session:
                    theory_injection = f"[Applied Theory: {', '.join(top_session)}]"
                    print(f"  -> Synthesized Theory: {theory_injection}")
                
                    uid = f"ml_theory_{int(time.time())}"
                    rel_entry = (
                        f"\n[THEORY]\nID={uid}\nTYPE=TOPIC\n"
                        f"TOPIC=ML Brainstorm: {processed_input[:30]}\n"
                        f"PROPOSED_TEXT={', '.join(top_session)}\n"
                        f"SOURCE=LiveML_TheoryEngine\nSTATUS=PENDING\n[/THEORY]\n"
                    )
                    append_memory_file(
                        EXPERIMENTAL_TXT,
                        rel_entry,
                        what="unverified ML brainstorm",
                        why="experimental.txt owns tentative theories until verification or promotion"
                    )
                    print("  -> Logged to experimental.txt pending verification/promotion.")

        use_hm = False; draft_thought = ""
        if hm_points > 0:
            hm_points -= 1; save_state()
            print(f"[Hm Engine] Consumed 1 Hm Point (Remaining: {hm_points}). Opening internal scratchpad...")
            use_hm = True
            draft_prompt = session_history + f"User: {processed_input}\nAssistant: {theory_injection}\n[Internal Thought]" if theory_injection else session_history + f"User: {processed_input}\nAssistant: [Internal Thought]"
            if len(draft_prompt) > context_size: draft_prompt = draft_prompt[-context_size:]
            d_inputs = tokenizer(draft_prompt, return_tensors="pt").to(device)
            with torch.no_grad():
                d_outputs = model.generate(**d_inputs, max_new_tokens=50, pad_token_id=tokenizer.eos_token_id, do_sample=True, temperature=dynamic_temp)
            draft_thought = tokenizer.decode(d_outputs[0][d_inputs['input_ids'].shape[1]:], skip_special_tokens=True).strip()
            if not draft_thought: draft_thought = "..."
            print(f"Brain (Internal Draft): {colorize_cognition(draft_thought)}")

        # -- TRANSIENT INPUT INTERPRETATION REGISTERS --
        # IR1/IR2/IR3 describe input. L1/L2/L3 are reserved for GPU/NPU/CPU
        # cache, routing, and control state.
        ir_state = build_input_register_state(processed_input)
        interpretation_scaffold = build_interpretation_scaffold(processed_input)
        relative_reference = relative_context_reference(processed_input)
        longitudinal_reference = longitudinal_context_for_prompt(processed_input)
        forgotten_reference = forget_context_for_prompt(processed_input)
        encoding_reference = unknown_character_encoding_map(processed_input)
        peer_reference = peer_engine_context("LLAMA")
        declared_reference = ""
        if user_declared_provenance:
            declared_reference = (
                "[USER_DECLARED_PROVENANCE]\n"
                + json.dumps(user_declared_provenance, ensure_ascii=False, sort_keys=True)
                + "\nATTRIBUTION_RULE=user assertion is provenance evidence, not independent verification\n"
                "[/USER_DECLARED_PROVENANCE]"
            )

        hardware_cache_state = check_internal_cache_state(processed_input)
        hardware_directive = (
            "\n" + hardware_cache_state + "\n"
            if hardware_cache_state else ""
        )

        schema_directive = f"\n[System Directive: {get_semantic_schema_prompt()}]\n"
        self_source_reference = get_aitech_self_source_reference(processed_input, max_chars=2600)
        self_directive = (
            "\n[CURRENT AItech self-source reference; use as authority for this running revision]\n"
            + self_source_reference + "\n[/CURRENT AItech self-source reference]\n"
            if self_source_reference else ""
        )

        source_specific_reference = source_notebook_context_for_prompt(
            processed_input, max_chars=1800
        )
        source_directive = (
            "\n" + source_specific_reference + "\n"
            if source_specific_reference else ""
        )

        inference_scaffold = (
            f"\n{interpretation_scaffold}\n{ir_state}\n"
            + hardware_directive
            + ("\n" + declared_reference + "\n" if declared_reference else "")
            + ("\n" + relative_reference + "\n" if relative_reference else "")
            + ("\n" + longitudinal_reference + "\n" if longitudinal_reference else "")
            + ("\n" + forgotten_reference + "\n" if forgotten_reference else "")
            + ("\n" + encoding_reference + "\n" if encoding_reference else "")
            + ("\n" + peer_reference + "\n" if peer_reference else "")
        )

        base_prompt = (
            session_history + schema_directive + self_directive + source_directive
            + f"User: {processed_input}\n{inference_scaffold}Assistant:"
        )

        if theory_injection and use_hm:
            prompt = (
                session_history + schema_directive + self_directive + source_directive
                + f"User: {processed_input}\nAssistant: {theory_injection}\n"
                f"[Internal Thought] {draft_thought}\n{inference_scaffold}Assistant:"
            )
        elif theory_injection:
            prompt = (
                session_history + schema_directive + self_directive + source_directive
                + f"User: {processed_input}\nAssistant: {theory_injection}\n"
                f"{inference_scaffold}Assistant:"
            )
        elif use_hm:
            prompt = (
                session_history + schema_directive + self_directive + source_directive
                + f"User: {processed_input}\nAssistant: [Internal Thought] {draft_thought}\n"
                f"{inference_scaffold}Assistant:"
            )
        else:
            prompt = base_prompt

        #old string chopping logic        #old string chopping logic    
        #if len(prompt) > context_size: prompt = prompt[-context_size:]
        inputs = tokenizer(prompt, return_tensors="pt").to(device)

        with torch.no_grad():
            outputs = model.generate(
                **inputs, max_new_tokens=TRAINING_GENERATION_MAX_CFG, min_new_tokens=min_tokens,
                pad_token_id=tokenizer.eos_token_id, do_sample=True, 
                temperature=dynamic_temp, repetition_penalty=dynamic_rep_penalty
            )

        response = tokenizer.decode(outputs[0][inputs['input_ids'].shape[1]:], skip_special_tokens=True).strip()
        
        # ── COGNITIVE RESONANCE ENGINE V2 (Iterative Self-Inquiry) ──
        import re as _re
        # Detect loops repeating 2 times in a row (3 total occurrences)
        loop_match = _re.search(r'(.{4,30}?)\1{2,}', response)
        if not loop_match:
            loop_match = _re.search(r'(?i)(\b\w{3,}\b)(?:[\s>|:,-]+\1){2,}', response)

        if loop_match:
            stuck_concept = loop_match.group(1).strip(" >|-:.,\n[]")
            if stuck_concept and len(stuck_concept) > 2:
                sys.stdout.write(f"\r\033[K\n\033[1;35m[Cognitive Resonance] Subconscious loop detected on '{stuck_concept}'. Scanning local memory...\033[0m\n")
                sys.stdout.flush()
                
                # Action 1: Scan local text files (The Hippocampus)
                local_context = cognitive_resonance_memory_context(stuck_concept, max_chars=1500)
                
                if len(local_context.strip()) > 50:
                    sys.stdout.write(f"\033[1;35m[Cognitive Resonance] Local data found. Re-entering inference to evolve response...\033[0m\n")
                    sys.stdout.flush()
                    injection = f"[Internal Recall on '{stuck_concept}': {local_context.strip()}]"
                else:
                    # Action 2: Qwen Fallback (The Prefrontal Cortex)
                    sys.stdout.write(f"\033[1;35m[Cognitive Resonance] Puzzle-solving data not present. Querying Cortex (Qwen)...\033[0m\n")
                    sys.stdout.flush()
                    qwen_expansion = ping_qwen(
                        f"The local trainable subconscious PyTorch model is stuck in a curiosity loop trying to resolve the concept '{stuck_concept}'. "
                        f"Provide a concise, dense expansion that distinguishes facts from hypotheses and helps the local model leave the repetition attractor.",
                        explicit=True
                    )
                    injection = f"[possible code or poem type writer block detected on:\n '{stuck_concept}': {qwen_expansion}]"

                # Action 3: Relay into the next loop (Re-generation)
                retry_prompt = prompt + f"\n{injection}\nAssistant:"
                retry_inputs = tokenizer(retry_prompt, return_tensors="pt", truncation=True, max_length=MODEL_CONTEXT_TOKENS).to(device)
                
                with torch.no_grad():
                    # Generate again with a slight rep_penalty bump to ensure it doesn't re-loop immediately
                    retry_outputs = model.generate(
                        **retry_inputs, max_new_tokens=TRAINING_GENERATION_MAX_CFG, min_new_tokens=min_tokens,
                        pad_token_id=tokenizer.eos_token_id, do_sample=True, 
                        temperature=dynamic_temp, repetition_penalty=dynamic_rep_penalty + 0.15 
                    )
                
                evolved_response = tokenizer.decode(retry_outputs[0][retry_inputs['input_ids'].shape[1]:], skip_special_tokens=True).strip()
                
                # Retrieval/Qwen injection is transient inference context, not public output.
                # Train the evolved answer rather than the hidden intervention text.
                response = evolved_response
                update_gui_chat("SYS", f"Curiosity loop evolved on: {stuck_concept}")
        # ─────────────────────────────────────────────────────────────-

        # Honor L2/L3 control tags, then strip them from user-facing text.
        response = process_autonomic_cache_routing(response)

        update_gui_chat("AI", response)
        is_eos = (len(response) == 0)
        eos_history.append(is_eos)

        train_target_text = ""; memory_log_text = ""; skip_training = False
        if chat_governance.get("training_allowed") is False:
            skip_training = True
            print(f"[Source Governance] Live training disabled for this turn: {chat_governance.get('reason')}")

        if is_eos:
            if silence_points > 0:
                silence_points -= 1; save_state()
                print(f"Mouth: [Silence] (Consumed 1 Silence Point | Remaining: {silence_points})")
                last_prompt = processed_input; last_response = ""; train_target_text = ""; memory_log_text = "[Intentional Silence]"
            else:
                print("Mouth: [Model Output Silence / EOS Token]")
                print("[Live Training] Skipped: Refusing to train on silent output.")
                continue

        if not is_eos:
            if use_pinned_terminal:
                _dashboard_publish("MOUTH", response, add_history=False)
            print(f"Mouth: {colorize_cognition(response)}")
            publish_headset_output(response, source="Interactive Chat")
            publish_vision_output(response, source="Interactive Chat")
            update_gui_chat("AI", response) # Placed where model output is decoded and printed.
            parse_and_render_response(response)
            last_prompt = processed_input; last_response = response
        
            if theory_injection and use_hm: train_target_text = f"{theory_injection}\n[Internal Thought] {draft_thought}\nAssistant: {response}"
            elif theory_injection: train_target_text = f"{theory_injection}\nAssistant: {response}"
            elif use_hm: train_target_text = f"[Internal Thought] {draft_thought}\nAssistant: {response}"
            else: train_target_text = response
            memory_log_text = train_target_text

            if neutral_points >= 1.0 and not skip_training:
                neutral_points -= 1.0; save_state()
                print(f"\n[Live Training] Skipped: Consumed 1 Neutral Point (Bank: {neutral_points}). Weights remain unchanged.")
                skip_training = True

        if not skip_training:
            print("\n[Live Training] Absorbing interaction into weights...")
             # GUI PROGRESS:
             # The terminal already reports the training stage, but GUI.sh only knows
             # about progress values written into textart.txt.
             #
             # Keep these updates here so both interfaces describe the same operation.        
            update_gui_stats(10,"TRAINING","Preparing interaction for live weight update")
            model.train() 
            t_stamp = time.strftime('%Y-%m-%dT%H:%M:%S')
        
            train_text = f"User: {processed_input}\nAssistant: {train_target_text}<|endoftext|>"
            train_inputs = tokenizer(train_text, return_tensors="pt", truncation=True, max_length=1536).to(device)
            update_gui_stats(35,"TRAINING","Interaction encoded")
            optimizer.zero_grad()
            loss = model(input_ids=train_inputs["input_ids"], attention_mask=train_inputs["attention_mask"], labels=train_inputs["input_ids"].clone()).loss
            loss.backward()
            update_gui_stats(85, "TRAINING", "Backpropagation complete")
            optimizer.step()
            print(f"[Live Training] Synapses updated | "f"Loss: {loss.item():.4f}")
             # Leave 100% visible until another operation changes the GUI state.
             # Do not immediately reset to zero here or GUI.sh may never display
             # the completed state between its polling intervals.
            update_gui_stats(100, "TRAINED", f"Synapses updated | Loss: {loss.item():.4f}")
    
        response_event = record_context_event(
            "ASSISTANT_RESPONSE",
            memory_log_text,
            {
                "user_input": processed_input[:4000],
                "qwen_provenance": _LAST_QWEN_PROVENANCE,
                "user_declared_provenance": user_declared_provenance,
                "chat_governance": chat_governance,
            }
        )
        interaction_log = f"\n[{time.strftime('%Y-%m-%dT%H:%M:%S')}] User: {processed_input}\nAssistant: {memory_log_text}\n"
        session_history += interaction_log
        mark_wake_consolidation_if_needed()
        append_memory_file(CHAT_LOG, interaction_log, what="chronological interaction event", why="journal.txt owns chronological interactions and provenance")

    idle_daemon_running = False
    if use_pinned_terminal:
        AUTOKERNEL_DASHBOARD_ENABLED = False
        sys.stdout = _real_stdout
        with ui_lock:
            _real_stdout.write("\033[?1000l\033[?1006l\033[r\033[2J\033[1;1H")
            _real_stdout.flush()
        print("Exiting orchestrator. Terminal margins reset.")


# =============================================================================
# ENTRY POINT — MODE SELECTOR
# =============================================================================
if __name__ == "__main__":
    publish_ai_state("STAGE", "MENU")
    publish_ai_state("ACTIVITY", "WAITING")
    publish_ai_behavior("normal")
    import sys as _sys
    _pre = os.environ.get("TRAIN_BASE_MODE", "").strip().lower()
    if not _pre:
        print()
        print("\033[1;36m" + "=" * 62)
        print("  llama_chat+display+train_b-m-e.py  \u2014  Llama Base Engine")
        print("=" * 62 + "\033[0m")
        print()
        print("  \033[1mtrain\033[0m  (t)  Multimodal Llama 4M/15M training")
        print("               7 dirs, -100 masking, Accelerate fallback")
        print()
        print("  \033[1mchat\033[0m   (c)  Full chat_and_display_interactivev3 session")
        print("               Triage, gentext, ponder, CNSL, media, IPC")
        print()
        print("\033[1;36m" + "=" * 62 + "\033[0m")
        print()
        try:
            _pre = input("  Mode [train / chat, default = chat]: ").strip().lower()
        except (EOFError, KeyboardInterrupt):
            print(); _sys.exit(0)
    if _pre in ("t", "train", "training"):
        run_training_mode()
    else:
        run_chat_mode()

