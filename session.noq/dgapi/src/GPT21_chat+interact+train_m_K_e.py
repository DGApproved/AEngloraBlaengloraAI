import os, sys, time, re, torch, json, shutil, threading, random, socket, hashlib
import wave, struct, math, subprocess, platform, difflib
import urllib.request
from pathlib import Path
from collections import deque
from torch.utils.data import Dataset, DataLoader
from transformers import (
    GPT2Tokenizer, GPT2LMHeadModel, GPT2Config,
    LlamaForCausalLM, LlamaConfig,
)
from torch.optim import AdamW
try:
    from datasets import Dataset as HFDataset
    HF_DATASETS_AVAILABLE = True
except ImportError:
    HFDataset = None
    HF_DATASETS_AVAILABLE = False

try:
    import psutil
    PSUTIL = True
except ImportError:
    PSUTIL = False

try:
    from PIL import Image
    PIL_AVAILABLE = True
except ImportError:
    PIL_AVAILABLE = False

# ── GUI AND ARCHITECTURE PATHS ──────────────────────────────────────────────
BASE_DIR = os.getcwd()
NOQ_DIR  = os.environ.get("AITECH_NOQ_DIR", os.path.join(BASE_DIR, "session.noq"))
TEXTART  = os.path.join(NOQ_DIR, "textart.txt")
CHATART  = os.path.join(NOQ_DIR, "chatart.txt")
ASCIIART = os.path.join(NOQ_DIR, "asciiart.txt")
GPU_DIR  = os.path.join(NOQ_DIR, "dgapi", "gpu")

DGAPI_DIR    = os.path.join(NOQ_DIR, "dgapi")
SYSTEM_DIR   = os.path.join(DGAPI_DIR, "system")
DATAS_DIR    = os.path.join(DGAPI_DIR, "datas")
VIRTUAL_DIR  = os.path.join(DGAPI_DIR, "virtual")
OVERFLOW_DIR = os.path.join(DGAPI_DIR, "overflow")
QUESTIONS_PATH = os.path.join(OVERFLOW_DIR, "questions.txt")
EXT_DGAPI_DIR = os.environ.get(
    "AITECH_EXT_DGAPI_DIR",
    os.path.join(os.path.dirname(os.path.abspath(NOQ_DIR)), "dgapi"),
)
GENTEXT_DIR  = os.path.join(DGAPI_DIR, "gentext")
CPU_DIR      = os.path.join(DGAPI_DIR, "cpu")
NPU_DIR      = os.path.join(DGAPI_DIR, "npu")
MEMORY_DIR   = os.path.join(NOQ_DIR, "data", "memory")
TRAIN_DIR    = os.path.join(NOQ_DIR, "data", "text")
OUTPUT_DIR   = os.path.join(NOQ_DIR, "data", "hex")
ALPHABET_DIR = os.path.join(NOQ_DIR, "data", "alphabet")
HEXABET_DIR  = os.path.join(NOQ_DIR, "data", "hexabet")
NUM_DIR      = os.path.join(NOQ_DIR, "data", "num")
HEX_DIR      = os.path.join(NOQ_DIR, "data", "hex")

# All 7 training domains (mirrors train_base_multimodal_decayv2.py)
BASE_DATA_DIRS = [
    NUM_DIR, HEX_DIR, HEXABET_DIR, ALPHABET_DIR,
    MEMORY_DIR, DATAS_DIR, VIRTUAL_DIR,
]
# ── DGAPI TOPOLOGY ────────────────────────────────────────────────────────────
# Kept identical to llama_chat. Before this, GPT21 read INTAKE_DIR as
# session.noq/dgapi/intake while llama_chat read it as $SET_DIR/dgapi, so the two
# engines triaged into different processed/ folders and neither saw the other's
# work. INTAKE_DIR is the EXTERNAL drop root in both engines now.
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

INTAKE_DIR    = EXT_DGAPI_DIR
PROCESSED_DIR = EXT_PROCESSED_DIR

MEMORY_SCHEMA_PATH   = os.path.join(SYSTEM_DIR, "memory_schema.json")
MEMORY_WEIGHTS_PATH  = os.path.join(MEMORY_DIR, "weights.txt")
GENTEXT_SCHEMA_PATH  = os.path.join(DGAPI_DIR, "gentext_schema.json")
COLLISION_LEDGER     = os.path.join(SYSTEM_DIR, "write_ledger.json")
CONF_LOG             = os.path.join(SYSTEM_DIR, "confidence.json")
THEORY_JSON          = os.path.join(SYSTEM_DIR, "theory_weights.json")
SWAP_FILE            = os.path.join(DGAPI_DIR, "swap.txt")
TRASH_XTX            = os.path.join(MEMORY_DIR, "trash.xtx")
CHAT_LOG             = os.path.join(DATAS_DIR, "journal.txt")
AMDREAM_TXT          = os.path.join(MEMORY_DIR, "amdream.txt")
IMAGES_TXT           = os.path.join(MEMORY_DIR, "images.txt")
AUDIO_TXT            = os.path.join(MEMORY_DIR, "audio.txt")
VIDEO_TXT            = os.path.join(MEMORY_DIR, "video.txt")
MEMORY_MANIFEST_JSON = os.path.join(SYSTEM_DIR, "memory_manifest.json")
DEFINITIONS_TXT      = os.path.join(DATAS_DIR, "definitions.txt")
FACTS_TXT            = os.path.join(DATAS_DIR, "facts.txt")
DECISIONS_TXT        = os.path.join(DATAS_DIR, "decisions.txt")
ERRORS_TXT           = os.path.join(DATAS_DIR, "errors.txt")
EXPERIMENTAL_TXT     = os.path.join(DATAS_DIR, "experimental.txt")
ACTIVE_CONTEXT_TXT   = os.path.join(DATAS_DIR, "active_context.txt")

MODEL_DIR = "session.noq/models/hf_knowledge_model"

# ── MASTER CONFIGURATION BUS (prompts.txt) ──────────────────────────────────
PROMPTS_TXT = os.path.join(DGAPI_DIR, "prompts.txt")

def _load_prompts_and_config(path=PROMPTS_TXT):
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

def _cfg_host(name, default="127.0.0.1"):
    value = str(PROMPT_CONFIG.get(name, default) or default).strip()
    value = re.sub(r"^https?://", "", value, flags=re.I).split("/", 1)[0].strip()
    return value or default

# ── SHARED SENSORY & IPC PINS ───────────────────────────────────────────────
QWEN_LOCAL_PORT_CFG            = _cfg_int("QWEN_LOCAL_PORT", 5678, 1, 65535)
QWEN_LOCAL_IP_CFG              = _cfg_host("QWEN_LOCAL_IP")
QWEN_MODEL_NAME_CFG            = str(PROMPT_CONFIG.get("QWEN_MODEL_NAME", "qwen2.5-coder:7b") or "qwen2.5-coder:7b").strip()
QWEN_HTTP_TIMEOUT_CFG          = _cfg_int("QWEN_HTTP_TIMEOUT", 60, 1, 600)

# Shared training-window vocabulary. These are orchestration/context limits;
# individual architectures may choose smaller actual forward windows.
TRAINING_MODEL_CONTEXT_CFG     = _cfg_int("TRAINING_MODEL_CONTEXT_TOKENS", 8192, 256, 131072)
TRAINING_RUNTIME_CONTEXT_CFG   = _cfg_int("TRAINING_RUNTIME_CONTEXT_TOKENS", 8192, 50, TRAINING_MODEL_CONTEXT_CFG)
TRAINING_TOKENIZER_MAX_CFG     = _cfg_int("TRAINING_TOKENIZER_MAX_TOKENS", 2048, 128, TRAINING_MODEL_CONTEXT_CFG)
TRAINING_BATCH_SEQUENCE_CFG    = _cfg_int("TRAINING_BATCH_SEQUENCE_TOKENS", 512, 64, TRAINING_MODEL_CONTEXT_CFG)

TRAINING_TERRITORY_ROOT        = NOQ_DIR

SENSORY_LEFT_EAR_TCP_PORT_CFG  = _cfg_int("SENSORY_LEFT_EAR_TCP_PORT", 6556, 1, 65535)
SENSORY_LEFT_EAR_TCP_IP_CFG    = _cfg_host("SENSORY_LEFT_EAR_TCP_IP")

SENSORY_RIGHT_EAR_UDP_PORT_CFG = _cfg_int("SENSORY_RIGHT_EAR_UDP_PORT", 6556, 1, 65535)
SENSORY_RIGHT_EAR_UDP_IP_CFG   = _cfg_host("SENSORY_RIGHT_EAR_UDP_IP")

SENSORY_MOUTH_HTTP_PORT_CFG    = _cfg_int("SENSORY_MOUTH_HTTP_PORT", 6776, 1, 65535)
SENSORY_MOUTH_HTTP_IP_CFG      = _cfg_host("SENSORY_MOUTH_HTTP_IP")

def _scan_knowledge_models(models_root=os.path.join(NOQ_DIR, "models")):
    """
    Scan the same checkpoint library as the Llama selector and label whether each
    checkpoint can be loaded by GPT2LMHeadModel.
    """
    found = []
    if not os.path.isdir(models_root):
        return found
    for entry in sorted(os.listdir(models_root)):
        full = os.path.join(models_root, entry)
        cfg_path = os.path.join(full, "config.json")
        if not os.path.isdir(full) or not os.path.isfile(cfg_path):
            continue
        info = {
            "path": full, "name": entry, "size_label": "?",
            "hidden_size": "?", "num_layers": "?",
            "compatibility": "UNKNOWN", "compat_reason": "config unreadable",
        }
        try:
            with open(cfg_path, "r", encoding="utf-8") as f:
                cfg = json.load(f)
            model_type = str(cfg.get("model_type", "") or "").lower()
            architectures = [str(x) for x in cfg.get("architectures", [])]
            compatible = model_type == "gpt2" or "GPT2LMHeadModel" in architectures
            info["compatibility"] = "COMPATIBLE" if compatible else "INCOMPATIBLE"
            info["compat_reason"] = (
                "GPT2LMHeadModel"
                if compatible
                else (model_type or (architectures[0] if architectures else "unknown architecture"))
            )
            h = int(cfg.get("n_embd", cfg.get("hidden_size", 0)) or 0)
            l = int(cfg.get("n_layer", cfg.get("num_hidden_layers", 0)) or 0)
            v = int(cfg.get("vocab_size", 50257) or 50257)
            info["hidden_size"] = h or "?"
            info["num_layers"] = l or "?"
            if h and l:
                # Approximate GPT-2 parameter count for selector display only.
                params = v*h + l*(12*h*h + 13*h) + v*h
                if params < 8_000_000:
                    info["size_label"] = f"{params/1e6:.1f}M"
                elif params < 1_000_000_000:
                    info["size_label"] = f"{params/1e6:.0f}M"
                else:
                    info["size_label"] = f"{params/1e9:.1f}B"
        except Exception as exc:
            info["compat_reason"] = type(exc).__name__
        found.append(info)
    return found


def _select_knowledge_model_interactive(models):
    """Select a GPT2-compatible knowledge checkpoint before chat starts."""
    print("\n" + "="*60)
    print("  GPT2 KNOWLEDGE MODEL SELECTOR")
    print("="*60)
    if not models:
        print("  No HuggingFace checkpoints found in session.noq/models/.")
        print("="*60)
        return None

    default_idx = 0
    for i, m in enumerate(models):
        if m.get("compatibility") == "COMPATIBLE" and "knowledge" in m["name"].lower():
            default_idx = i
            break
    else:
        for i, m in enumerate(models):
            if m.get("compatibility") == "COMPATIBLE":
                default_idx = i
                break

    for i, m in enumerate(models):
        marker = " [default]" if i == default_idx else ""
        compat = (
            "[COMPATIBLE]"
            if m.get("compatibility") == "COMPATIBLE"
            else f"[{m.get('compatibility','UNKNOWN')}: {m.get('compat_reason','unknown')}]"
        )
        size = f" ~{m['size_label']}" if m.get("size_label") != "?" else ""
        print(
            f"  {i+1}) {m['name']}{size} hidden={m.get('hidden_size','?')} "
            f"layers={m.get('num_layers','?')}  {compat}{marker}"
        )
    print("  0) Cancel")
    print("="*60)

    while True:
        try:
            raw = input(f"  Select knowledge model [1-{len(models)}, 0=cancel, Enter={default_idx+1}]: ").strip()
        except (EOFError, KeyboardInterrupt):
            return None
        if raw == "":
            choice = default_idx + 1
        else:
            try:
                choice = int(raw)
            except ValueError:
                print("  Enter a listed model number.")
                continue
        if choice == 0:
            return None
        if not (1 <= choice <= len(models)):
            print("  Enter a listed model number.")
            continue
        selected = models[choice - 1]
        if selected.get("compatibility") != "COMPATIBLE":
            print(
                f"  [Model] {selected['name']} cannot be loaded by GPT2LMHeadModel "
                f"({selected.get('compat_reason','unknown architecture')})."
            )
            continue
        print(f"  [Model] Selected: {selected['name']} ({selected.get('size_label','?')})")
        return selected["path"]

last_training_read  = "none"
last_training_store = "none"

for d in [SYSTEM_DIR, DATAS_DIR, VIRTUAL_DIR, GENTEXT_DIR, MEMORY_DIR,
          TRAIN_DIR, OUTPUT_DIR, ALPHABET_DIR, HEXABET_DIR, NUM_DIR,
          PROCESSED_DIR, CPU_DIR, GPU_DIR, NPU_DIR, OVERFLOW_DIR,
          EXT_BOOKS_DIR, EXT_IMAGES_DIR, EXT_AUDIO_DIR, EXT_VIDEO_DIR, EXT_PROCESSED_DIR, EXT_OUTPUT_DIR,
          INT_BOOKS_DIR, INT_IMAGES_DIR, INT_AUDIO_DIR, INT_VIDEO_DIR, INT_PROCESSED_DIR, INT_INTAKE_DIR]:
    os.makedirs(d, exist_ok=True)

try:
    with open(MEMORY_SCHEMA_PATH, "r", encoding="utf-8") as f:
        MEMORY_SEMANTICS = json.load(f).get("files", {})
except Exception:
    MEMORY_SEMANTICS = {}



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
        world = os.path.realpath(NOQ_DIR)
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


SPECIAL_TOKENS = [
    "<|system|>", "<|user|>", "<|assistant|>", "<|endoftext|>",
    "<|dict|>", "<|thesaurus|>", "<|almanac|>", "<|dramatis_personae|>",
    "<|math_codex|>", "<|subject_ref|>", "<|self_story|>",
    "<|image_start|>", "<|image_end|>", "<|video_start|>", "<|video_end|>"
]

FFMPEG_AVAILABLE         = shutil.which("ffmpeg") is not None
# AItech.sh sets this to "1" when the user agrees to install Accelerate
# after a native training failure (exit code 42).
USE_ACCELERATE_FALLBACK  = os.environ.get("AITECH_ACCELERATE_FALLBACK", "0") == "1"
NATIVE_FALLBACK_EXIT_CODE = 42

# =============================================================================
# GUI HELPERS (shared between training and chat modes)
# =============================================================================
def update_gui_stats(progress_val, label, sys_msg=""):
    os.makedirs(NOQ_DIR, exist_ok=True)
    cpu_load = f"{psutil.cpu_percent()}%" if PSUTIL else "N/A"
    ram_load = f"{psutil.virtual_memory().percent}%" if PSUTIL else "N/A"
    content = (
        f"[VIEW:commands] KNOWLEDGE ENGINE\n"
        f"Mode: {label}\n"
        f"[/VIEW]\n"
        f"[VIEW:stats] STATS\n"
        f"System: {sys_msg}\n"
        f"READING: {last_training_read}\n"
        f"STORING: {last_training_store}\n"
        f"CPU: {cpu_load} | RAM: {ram_load}\n"
        f"[/VIEW]\n"
        f"[PROGRESS:{progress_val}] {label}\n"
    )
    try:
        with open(TEXTART, "w", encoding="utf-8") as f:
            f.write(content)
    except Exception:
        pass

def update_gui_chat(role, text, max_lines=50):
    os.makedirs(NOQ_DIR, exist_ok=True)
    try:
        lines = []
        if os.path.exists(CHATART):
            with open(CHATART, "r", encoding="utf-8") as f:
                lines = f.readlines()
        lines.append(f"[{role}] {str(text).replace(chr(10), ' | ')}\n")
        if len(lines) > max_lines:
            lines = lines[-max_lines:]
        with open(CHATART, "w", encoding="utf-8") as f:
            f.writelines(lines)
    except Exception:
        pass

def write_art(*lines):
    try:
        os.makedirs(NOQ_DIR, exist_ok=True)
        with open(ASCIIART, "w", encoding="utf-8") as f:
            f.write("\n".join(str(l) for l in lines) + "\n")
    except OSError:
        pass

def write_text_view(name, title, *lines):
    """Write a [VIEW:name] block to textart.txt."""
    try:
        os.makedirs(NOQ_DIR, exist_ok=True)
        with open(TEXTART, "w", encoding="utf-8") as f:
            f.write(f"[VIEW:{name}] {title}\n")
            for line in lines:
                f.write(str(line) + "\n")
            f.write("[/VIEW]\n")
    except OSError:
        pass

def write_progress(pct, label=""):
    """Append a [PROGRESS:N] line to textart.txt."""
    try:
        with open(TEXTART, "a", encoding="utf-8") as f:
            f.write(f"[PROGRESS:{pct}] {label}\n")
    except OSError:
        pass

def note_training_read(path, what, why):
    global last_training_read
    last_training_read = f"{os.path.basename(path)} | {what} | WHY: {why}"

def note_training_store(path, what, why):
    global last_training_store
    last_training_store = f"{os.path.basename(path)} | {what} | WHY: {why}"

# =============================================================================
# SEMANTIC MEMORY HELPERS (shared)
# =============================================================================
def semantic_spec(filename):
    return MEMORY_SEMANTICS.get(os.path.basename(str(filename)).lower(), {})

def semantic_prefix(filename):
    spec = semantic_spec(filename)
    if not spec:
        return ""
    return (
        f"[MEMORY_ROLE:{spec.get('role','UNCLASSIFIED')}] "
        f"[MEMORY_PURPOSE:{spec.get('purpose','')}] "
    )


# =============================================================================
# INPUT INTERPRETATION REGISTERS + CONTEXT SCAFFOLDING
# =============================================================================
# IR1/IR2/IR3 are transient input-interpretation registers.  They are not the
# L1/L2/L3 hardware-inspired runtime cache hierarchy and are never, by
# themselves, durable semantic memory.
def build_input_register_state(text):
    raw = str(text or "")
    final_char = raw[-1:] if raw else ""
    ir1 = {
        "char": final_char,
        "hex": f"{ord(final_char):02X}" if final_char else "",
        "bin": f"{ord(final_char):08b}" if final_char else "",
        "dec": ord(final_char) if final_char else None,
    }
    ir2 = raw[-2:] if raw else ""

    stripped = raw.strip()
    mathish = bool(re.search(
        r"(?:\d\s*[+\-*/%^=<>]\s*\d|[(){}\[\]]|\b(?:sin|cos|tan|sqrt|log|sum|mean|median|variance|probability)\b)",
        stripped, re.I
    ))
    words = re.findall(r"[A-Za-z]+", stripped)
    symbols = re.findall(r'[^\w\s.,!?\'"]', stripped)
    if mathish:
        ir3_mode = "IR3_CALC"
    elif symbols and len(symbols) >= max(2, len(words)):
        ir3_mode = "IR3_THEORY"
    else:
        ir3_mode = "IR3_TEXT"

    return (
        "[INPUT_REGISTERS]\n"
        f"IR1_CHAR={ir1['char']!r} IR1_HEX={ir1['hex']} IR1_BIN={ir1['bin']} IR1_DEC={ir1['dec']}\n"
        f"IR2_LOCAL={ir2!r}\n"
        f"IR3_MODE={ir3_mode}\n"
        "NOTE=IR registers are transient interpretation state, not L1/L2/L3 cache and not durable memory.\n"
        "[/INPUT_REGISTERS]"
    )


def classify_linguistic_form(text):
    raw = str(text or "").strip()
    if not raw:
        return "NOISE"
    if re.search(r"\d\s*[+\-*/%^=<>]\s*\d", raw) or (
        re.search(r"[=+*/%^]", raw) and len(re.findall(r"[A-Za-z]+", raw)) <= 3
    ):
        return "SYMBOLIC"
    alpha = re.findall(r"[A-Za-z]+", raw)
    if not alpha:
        return "NOISE"
    if len(alpha) >= 2 and raw[:1].isupper() and raw[-1:] in ".!?":
        return "PROPER_SENTENCE"
    if len(alpha) >= 2 and (raw[-1:] in ".!?" or raw[:1].isupper()):
        return "SENTENCE_LIKE"
    if len(alpha) >= 1:
        return "PHRASE"
    return "NOISE"


def estimate_school_complexity(text):
    raw = str(text or "")
    words = re.findall(r"[A-Za-z]+", raw)
    if not words:
        return "FOUNDATIONAL"
    avg_word = sum(len(w) for w in words) / len(words)
    clauses = len(re.findall(r"[,;:]|\b(?:because|although|however|therefore|whereas|unless|while)\b", raw, re.I))
    symbolic = len(re.findall(r"[=+*/%^<>]|\b(?:variable|function|derivative|integral|algorithm|probability|hypothesis|architecture)\b", raw, re.I))
    specialist = len(re.findall(r"\b(?:epistemology|ontology|dimensional|semantic|inference|compiler|runtime|statistical|cognitive|provenance)\b", raw, re.I))
    score = (avg_word >= 5.2) + (len(words) >= 22) + (clauses >= 2) + (symbolic >= 2) + (specialist >= 1)
    if score >= 4:
        return "OPEN_ADVANCED"
    if score >= 2:
        return "MIDDLE"
    return "FOUNDATIONAL"


def build_interpretation_scaffold(text):
    form = classify_linguistic_form(text)
    complexity = estimate_school_complexity(text)
    return (
        "[INTERPRETATION_SCAFFOLD]\n"
        f"LINGUISTIC_FORM={form}\n"
        f"COMPLEXITY_BAND={complexity}\n"
        "STYLE_RULE=Input form is conditional evidence about desired output form, not evidence that the idea is true.\n"
        "RULE_STATUS=Competing or opposite style rules may also be valid in different contexts; evaluate with UNKNOWN/NO/UNLIKELY/MAYBE/LIKELY/YES reasoning.\n"
        "GRAMMAR_HINT=Capitalization and terminal punctuation are evidence, not absolute proof, of a proper sentence; imperatives may have an implicit subject.\n"
        "UTILITY_RULE=Do not degrade code, filenames, commands, math, or other task-critical information merely to imitate malformed input.\n"
        "MIXED_COMPLEXITY=Complex material may contain multiple complexity bands and can be decomposed rather than forced into one grade-equivalent label.\n"
        "[/INTERPRETATION_SCAFFOLD]"
    )


def _hardware_context_relevant(text):
    return bool(re.search(
        r"\b(?:l1|l2|l3|gpu|npu|cpu|cache|ledger|prediction|queue|daemon|orchestrator|scheduler|training|inference|device|hardware|clutch|halt|route|routing)\b",
        str(text or ""), re.I
    ))


def check_internal_cache_state(query_text="", max_chars=1200, daemon_active=None):
    """Bounded, relevance-gated L1/L2/L3 operational context.

    L1 = GPU fast prediction cache, L2 = NPU intermediate queue,
    L3 = CPU general-control/fallback/clutch.  Retained files are explicitly
    marked stale/not-live when the local daemon is inactive.
    """
    if not _hardware_context_relevant(query_text):
        return ""
    active = bool(daemon_active)
    state = "ACTIVE" if active else "INACTIVE_RETAINED"
    parts = [
        "[HARDWARE_CACHE_STATE]",
        f"DAEMON_STATE={state}",
        "SEMANTICS=L1 GPU fast prediction; L2 NPU intermediate queue/reflection; L3 CPU general-control/fallback/clutch.",
        "SEPARATION=IR1/IR2/IR3 are transient input registers and are not hardware cache layers.",
    ]

    l1_predictions = os.path.join(GPU_DIR, "predictions.txt")
    if os.path.isfile(l1_predictions):
        try:
            txt = Path(l1_predictions).read_text(encoding="utf-8", errors="ignore")[-400:]
            parts.append("L1_PREDICTIONS=" + txt.replace("\n", " | "))
        except Exception:
            pass

    if os.path.isdir(NPU_DIR):
        try:
            queued = [n for n in os.listdir(NPU_DIR) if not n.startswith(".")][:12]
            if queued:
                parts.append("L2_QUEUE_FILES=" + ", ".join(queued))
        except Exception:
            pass

    l3_clutch = os.path.join(CPU_DIR, "kqkkqq.txt")
    if os.path.isfile(l3_clutch):
        try:
            txt = Path(l3_clutch).read_text(encoding="utf-8", errors="ignore")[-400:]
            parts.append("L3_CLUTCH_TAIL=" + txt.replace("\n", " | "))
        except Exception:
            pass

    if not active:
        parts.append("STALE_RULE=Existing ledgers may be useful retained state but do not imply active processing.")
    parts.append("USE_RULE=Do not inject cache state merely because a file exists; use it only when relevant to the current task.")
    parts.append("DURABILITY=Operational cache context is transient and must not automatically become semantic memory or a live-training target.")
    parts.append("[/HARDWARE_CACHE_STATE]")
    return "\n".join(parts)[:max_chars]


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


# ── KNOWLEDGE CONTRACT (GPT21 synchronized copy) ────────────────────────────
# AutoKernel(71)-AbacusAI (AItech v0.1.76-AbacusAI): Darek: "GPT21 should have
# syncronized abilities, even if the implementation to enable those features
# differ."  The block below is the same knowledge contract the Llama trainer
# carries (SourceRecord, layers, namespaces, ROOT checkpoint/validation,
# relationships, Learning Configuration stamp, self-knowledge of AutoKernel.sh
# and growing derived book maps).  It is a copy, not a shared module, because
# each generated trainer is a standalone file.  Keep both copies in step.
# The GPT21 trainer names its folders differently, so the few names the copy
# needs are mapped onto GPT21's own layout here (same session.noq folders).
SESSION_DIR = NOQ_DIR                                   # Llama name for session.noq
MODELS_DIR = os.path.join(NOQ_DIR, "models")            # session.noq/models
# Same extension sets as the Llama trainer's training territory.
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
    """Path relative to session.noq (GPT21's TRAINING_TERRITORY_ROOT)."""
    rel = os.path.relpath(os.path.realpath(path), TRAINING_TERRITORY_ROOT)
    if rel == ".":
        return ""
    return os.path.normpath(rel)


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



# =============================================================================
# SOURCE-SPECIFIC LEARNED NOTEBOOKS
# =============================================================================
def _safe_source_notebook_name(filename):
    stem = Path(str(filename)).stem.lower()
    slug = re.sub(r"[^a-z0-9]+", "_", stem).strip("_") or "source"
    return f"learned_{slug[:80]}.txt"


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
    try:
        files = [os.path.join(GENTEXT_DIR, n) for n in os.listdir(GENTEXT_DIR)
                 if n.startswith("learned_") and n.endswith(".txt")]
        files.sort(key=lambda x: os.path.getmtime(x), reverse=True)
        if not files:
            return ""
        text = Path(files[0]).read_text(encoding="utf-8", errors="ignore")[-max_chars:]
        return f"[RECENT_SOURCE_NOTEBOOK:{os.path.basename(files[0])}]\n{text}\n[/RECENT_SOURCE_NOTEBOOK]"
    except Exception:
        return ""


def _reference_index_path():
    path = os.path.join(DGAPI_DIR, "reference_maps", "restricted_sources.jsonl")
    try:
        os.makedirs(os.path.dirname(path), exist_ok=True)
    except OSError:
        pass
    return path


def _write_reference_index(path, relpath, policy):
    """
    GPT2 parity helper: fingerprint a reference-only source without copying its
    body into training or source notebooks.  Page numbers are PAGE_HINT values
    derived from form-feed boundaries, not claims about a parsed document format.
    """
    rec = {
        "path": "session.noq/" + relpath,
        "reason": policy.get("reason", ""),
        "license_file": policy.get("license_file", ""),
        "license_id": policy.get("license_id", ""),
        "source_state": policy.get("source_state", "REFERENCE_ONLY"),
        "extension": policy.get("media_extension", ""),
        "sha256": "",
        "line_fingerprints": [],
        "index_complete": False,
        "indexed_bytes": 0,
        "total_bytes": 0,
    }
    try:
        rec["total_bytes"] = os.path.getsize(path)
    except OSError:
        rec["total_bytes"] = 0

    rec["indexed_bytes"] = min(rec["total_bytes"], 4_000_000) if rec["total_bytes"] else 0
    rec["index_complete"] = bool(rec["total_bytes"] and rec["total_bytes"] <= 4_000_000)

    try:
        h = hashlib.sha256()
        with open(path, "rb") as f:
            while True:
                chunk = f.read(1024 * 1024)
                if not chunk:
                    break
                h.update(chunk)
        rec["sha256"] = h.hexdigest()
    except OSError:
        pass

    body = _source_prefix_text(path, 4_000_000)
    if body:
        page_hint = 1
        line_no = 0
        for raw_line in body.splitlines():
            line_no += 1
            page_hint += raw_line.count("\f")
            norm = re.sub(r"\s+", " ", raw_line).strip()
            if len(norm) < 12:
                continue
            rec["line_fingerprints"].append({
                "page_hint": page_hint,
                "line": line_no,
                "sha256": hashlib.sha256(
                    norm.encode("utf-8", errors="ignore")
                ).hexdigest(),
            })
            if len(rec["line_fingerprints"]) >= 4096:
                break

    _append_jsonl(_reference_index_path(), rec)
    return rec


def index_reference_only_source(path, relpath, policy):
    """Compatibility alias shared with the Llama-side naming."""
    return _write_reference_index(path, relpath, policy)


def generate_reference_only_record(path, relpath, policy):
    """
    Return a structural training-map record without the restricted body.  This
    describes the boundary/policy only and does not promote source text.
    """
    rec = _write_reference_index(path, relpath, policy)
    return (
        "User: Interpret this source-use boundary.\n"
        "Assistant: [REFERENCE_ONLY_SOURCE] "
        f"path={rec.get('path')} "
        f"state={rec.get('source_state')} "
        f"license={rec.get('license_id') or 'UNKNOWN'} "
        f"reason={rec.get('reason') or 'policy restricted'} "
        f"index_complete={rec.get('index_complete')} "
        f"indexed_bytes={rec.get('indexed_bytes')} "
        f"total_bytes={rec.get('total_bytes')}. "
        "The source body is not a training target. Recognition may use bounded "
        "fingerprints while preserving provenance."
    )


def restricted_reference_context_for_prompt(prompt_text, max_chars=1400):
    index_path = _reference_index_path()
    if not os.path.isfile(index_path):
        return ""

    raw = str(prompt_text or "")
    candidates = []
    for part in raw.splitlines():
        norm = re.sub(r"\s+", " ", part).strip()
        if len(norm) >= 12:
            candidates.append(norm)
    for part in re.split(r"(?<=[.!?;{}])\s+", raw):
        norm = re.sub(r"\s+", " ", part).strip()
        if len(norm) >= 20:
            candidates.append(norm)

    hashes = {
        hashlib.sha256(x.encode("utf-8", errors="ignore")).hexdigest()
        for x in candidates
    }
    if not hashes:
        return ""

    hits = []
    try:
        with open(index_path, "r", encoding="utf-8", errors="ignore") as f:
            for row in f:
                try:
                    item = json.loads(row)
                except Exception:
                    continue
                for fp in item.get("line_fingerprints", []):
                    if fp.get("sha256") in hashes:
                        hits.append((item, fp))
                        break
    except OSError:
        return ""

    if not hits:
        return ""

    lines = [
        "[REFERENCE_ONLY_RECOGNITION]",
        "The user supplied text matching a mapped reference-only source.",
        "Do not claim this recognition as original insight. Credit the mapped source.",
        "Do not reproduce unseen surrounding source text; explain related concepts from permitted/native knowledge.",
    ]
    for item, fp in hits[:8]:
        lines.append(
            f"source={item.get('path','unknown')} "
            f"page_hint={fp.get('page_hint','?')} "
            f"line={fp.get('line','?')} "
            f"policy={item.get('reason','REFERENCE_ONLY')} "
            f"license_file={item.get('license_file') or 'none'}"
        )
    lines.append("[/REFERENCE_ONLY_RECOGNITION]")
    return "\n".join(lines)[:max_chars]


def source_notebook_context_for_prompt(prompt_text, max_chars=1800):
    restricted=restricted_reference_context_for_prompt(prompt_text,max_chars=min(1200,max_chars))
    source_terms=re.search(r"\b(?:book|chapter|story|text|author|character|plot|theme|passage|source|document|script|code|program)\b",str(prompt_text or ""),re.I)
    if not source_terms and not restricted: return ""
    try:
        files=[os.path.join(GENTEXT_DIR,n) for n in os.listdir(GENTEXT_DIR) if n.startswith("learned_") and n.endswith(".txt")]
        if not files: return restricted
        words={w.lower() for w in re.findall(r"[A-Za-z0-9_]{3,}",str(prompt_text))}
        ranked=[]
        for path in files:
            name_words=set(re.findall(r"[a-z0-9_]{3,}",os.path.basename(path).lower()))
            ranked.append((len(words & name_words),os.path.getmtime(path),path))
        ranked.sort(reverse=True); path=ranked[0][2]
        body=Path(path).read_text(encoding="utf-8",errors="ignore")[-max_chars:]
        normal=(f"[SOURCE_SPECIFIC_REFERENCE:{os.path.basename(path)}]\n{body}\n"
                "INTERPRETATION_RULE=Distinguish literal source observations, model interpretations, user-attributed interpretations, and generalized facts.\n"
                "[/SOURCE_SPECIFIC_REFERENCE]")
        return (normal + ("\n"+restricted if restricted else ""))[:max_chars]
    except Exception:
        return restricted


def _append_qwen_source_interpretation(qwen_reply, abstract_thought=""):
    try:
        files = [os.path.join(GENTEXT_DIR, n) for n in os.listdir(GENTEXT_DIR)
                 if n.startswith("learned_") and n.endswith(".txt")]
        files.sort(key=lambda x: os.path.getmtime(x), reverse=True)
        if not files:
            return
        stamp = time.strftime("%Y-%m-%dT%H:%M:%S")
        with open(files[0], "a", encoding="utf-8") as f:
            f.write(
                f"\n[MODEL_INTERPRETATION]\ntimestamp: {stamp}\nmodel: Qwen\n"
                f"prompt_context: {str(abstract_thought)[:700]}\n"
                f"interpretation: {str(qwen_reply)[:2500]}\n"
                "authority: INTERPRETATION_NOT_UNIVERSAL_FACT\n[/MODEL_INTERPRETATION]\n"
            )
    except Exception:
        pass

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

# ── COMPUTATION-BASED AGING (read side) ───────────────────────────────────────
# The knowledge engine shares one clock with the base engine and the
# orchestrator. It advances the counter for its own prompts and can read the age
# of any tracked file, entry or token, but the ledger itself is written by
# whichever process owns the memory write.
COMPUTATION_COUNTER_PATH = os.path.join(SYSTEM_DIR, "computations.txt")
AGE_META_SECTION = "@computations"
AGE_BORN_SECTION = "@born"
AGE_DATE_SECTION = "@borndate"
AGE_SEEN_SECTION = "@seen"
AGE_USES_SECTION = "@uses"


def computation_now():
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
    n = computation_now() + 1
    try:
        os.makedirs(os.path.dirname(COMPUTATION_COUNTER_PATH), exist_ok=True)
        tmp = f"{COMPUTATION_COUNTER_PATH}.{os.getpid()}.tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            f.write(f"{n}\n")
            f.write("# AItech computation counter.\n")
            f.write("# One computation = one user prompt processed through the terminal front end.\n")
        os.replace(tmp, COMPUTATION_COUNTER_PATH)
    except Exception:
        return n
    return n


def _age_key(filename, key=None):
    return filename if key is None else f"{filename}::{key}"


def _load_age_sections():
    """Read only the @-prefixed aging sections out of weights.txt."""
    out = {}
    current = None
    try:
        with open(MEMORY_WEIGHTS_PATH, "r", encoding="utf-8", errors="ignore") as f:
            for raw in f:
                line = raw.strip()
                if not line or line.startswith("#"):
                    continue
                if line.startswith("[") and line.endswith("]"):
                    current = line[1:-1]
                    if current.startswith("@"):
                        out.setdefault(current, {})
                    continue
                if current and current.startswith("@") and "\t" in line:
                    k, v = line.split("\t", 1)
                    try:
                        out[current][k] = float(v)
                    except ValueError:
                        pass
    except Exception:
        return {}
    return out


def age_in_computations(filename, key=None):
    born = _load_age_sections().get(AGE_BORN_SECTION, {}).get(_age_key(filename, key))
    return None if born is None else max(0, computation_now() - int(born))


def computations_since_access(filename, key=None):
    seen = _load_age_sections().get(AGE_SEEN_SECTION, {}).get(_age_key(filename, key))
    return None if seen is None else max(0, computation_now() - int(seen))
def parse_weight_ledger_for_training():
    if not os.path.exists(MEMORY_WEIGHTS_PATH):
        return []
    try:
        note_training_read(
            MEMORY_WEIGHTS_PATH,
            "localized semantic token-importance ledger",
            "teach multi-bank model how importance differs by named store"
        )
        with open(MEMORY_WEIGHTS_PATH, "r", encoding="utf-8", errors="ignore") as f:
            content = f.read().strip()
        if not content:
            return []
        return [(
            "User: Interpret the current localized semantic weights ledger.\n"
            "Assistant: [MEMORY_WEIGHTS_LEDGER]\n" + content +
            "\n[/MEMORY_WEIGHTS_LEDGER]"
        )]
    except Exception:
        return []

def inject_tokenizer_patches(tokenizer, model):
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
                        name_token = f"<{parts[2].upper()}>"
                        new_tokens.extend([symbol, name_token])
        if new_tokens:
            added_count = tokenizer.add_tokens(list(set(new_tokens)))
            if added_count > 0:
                model.resize_token_embeddings(len(tokenizer))
                print(f"[System] Injected {added_count} tokenizer patches.")
    except Exception:
        pass

# =============================================================================
# COLLISION LEDGER (write log shared with orchestrator)
# =============================================================================
def _log_write_to_ledger(file_path, content, source="knowledge_engine"):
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
        cutoff = time.time() - 60.0
        existing = [e for e in existing if e.get("timestamp", 0) > cutoff]
        existing.append(entry)
        tmp = COLLISION_LEDGER + ".ke_tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(existing, f)
        os.replace(tmp, COLLISION_LEDGER)
    except Exception:
        pass

# =============================================================================
# MEMORY I/O (used in chat mode)
# =============================================================================
def memory_semantics(path):
    return MEMORY_SEMANTICS.get(os.path.basename(str(path)).lower(), {})

def append_memory_file(path, text, what=None, why=None):
    spec = memory_semantics(path)
    what = what or spec.get("role", "UNCLASSIFIED")
    why  = why  or spec.get("purpose", "explicit destination")
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "a", encoding="utf-8") as f:
        f.write(text)
    note_training_store(path, what, why)
    _log_write_to_ledger(path, text, source="knowledge_engine")
    if os.path.basename(str(path)).lower() == os.path.basename(TRASH_XTX).lower():
        try:
            marker = os.path.join(SYSTEM_DIR, "trash_wake.request")
            with open(marker, "w", encoding="utf-8") as f:
                f.write(str(time.time()))
        except Exception:
            pass

def _tail_text(text, max_chars):
    if len(text) <= max_chars:
        return text
    return "[...OLDER CONTENT OMITTED...]\n" + text[-max_chars:]

def load_goddess_memory_context(total_budget=24000):
    """
    Load named semantic memory files into the prompt context.
    Mirrors the same function in chat_and_display, but with a smaller
    default budget since the GPT2 knowledge model has a 512-token context.
    """
    files = [
        {"path": ACTIVE_CONTEXT_TXT, "role": "ACTIVE_CONTEXT",   "priority": 100, "max_chars": 3000},
        {"path": os.path.join(VIRTUAL_DIR, "persona.txt"),        "role": "PERSONA",       "priority": 95,  "max_chars": 2000},
        {"path": DECISIONS_TXT,       "role": "DECISIONS",        "priority": 85,  "max_chars": 2000},
        {"path": FACTS_TXT,           "role": "FACTS",            "priority": 80,  "max_chars": 3000},
        {"path": os.path.join(VIRTUAL_DIR, "encyclopedia.txt"),   "role": "ENCYCLOPEDIA",  "priority": 75,  "max_chars": 4000},
        {"path": os.path.join(DATAS_DIR, "dictionary.txt"),       "role": "DICTIONARY",    "priority": 70,  "max_chars": 2000},
        {"path": DEFINITIONS_TXT,     "role": "DEFINITIONS_RAW",  "priority": 68,  "max_chars": 2000},
        {"path": ERRORS_TXT,          "role": "ERRORS",           "priority": 45,  "max_chars": 1500},
        {"path": CHAT_LOG,            "role": "JOURNAL",          "priority": 20,  "max_chars": 4000},
    ]
    sections = []
    remaining = total_budget
    manifest  = []
    for spec in sorted(files, key=lambda s: s["priority"], reverse=True):
        path = spec["path"]
        if remaining <= 0 or not os.path.exists(path):
            continue
        try:
            raw = open(path, encoding="utf-8", errors="ignore").read().strip()
        except OSError:
            continue
        if not raw:
            continue
        allowed  = min(spec["max_chars"], remaining)
        selected = _tail_text(raw, allowed)
        sections.append(
            f"\n[MEMORY role={spec['role']} file={os.path.basename(path)}]\n"
            f"{selected}\n[/MEMORY]\n"
        )
        remaining -= len(selected)
        manifest.append({"role": spec["role"], "loaded": True})
    try:
        with open(MEMORY_MANIFEST_JSON, "w", encoding="utf-8") as f:
            json.dump({"updated": time.strftime('%Y-%m-%dT%H:%M:%S'),
                       "budget": total_budget, "files": manifest}, f, indent=2)
    except OSError:
        pass
    return "".join(sections), manifest

# =============================================================================
# HEX DUMP DECODE (Goddess Matrix training data format)
# =============================================================================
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
def generate_decay_variants(text, decay_unit, decay_value, is_percentage):
    if not text.strip():
        return []
    if decay_unit == 'single':
        return [text]
    if decay_unit == 'char':
        total = len(text)
        step  = max(1, int(total * (decay_value / 100.0))) if is_percentage else decay_value
        return [text[:l] for l in range(total, 0, -step)]
    if decay_unit == 'word':
        words = text.split()
        total = len(words)
        if total == 0:
            return [text]
        step = max(1, int(total * (decay_value / 100.0))) if is_percentage else decay_value
        return [" ".join(words[:l]) for l in range(total, 0, -step)]
    return [text]

class DecayDataset(Dataset):
    def __init__(self, text_list, tokenizer, max_length, decay_unit, decay_value, is_percentage):
        self.inputs = []
        for raw_text in text_list:
            variants = generate_decay_variants(raw_text, decay_unit, decay_value, is_percentage)
            for variant in variants:
                enc = tokenizer(variant, truncation=True, max_length=max_length,
                                padding="max_length", return_tensors="pt")
                self.inputs.append(enc['input_ids'].squeeze(0))

    def __len__(self):
        return len(self.inputs)

    def __getitem__(self, idx):
        return self.inputs[idx]

def run_base_training_mode():
    """
    Train the Llama 4M or 15M base model across all 7 multimodal directories.

    Ported from train_base_multimodal_decayv2.py:
      - LlamaForCausalLM architecture (not GPT2)
      - 4M (128-hidden) or 15M (256-hidden) model size
      - Multimodal ingestion: text, hex dump decoding, pixel decay for images
      - HuggingFace Dataset API with attention_mask and -100 padding masking
      - Native PyTorch training loop (CUDA > MPS > CPU)
      - Optional Accelerate fallback (AITECH_ACCELERATE_FALLBACK=1)
      - Exit code 42 signals AItech.sh that Accelerate should be offered
      - Saves to hf_4m_model or hf_base_model in session.noq/models/
    """
    print("\n" + "="*55)
    print("  GODDESS MATRIX — BASE MODEL TRAINING")
    print("="*55)
    print("  4m  : ~4M development preset | 128-hidden | faster iteration")
    print("  15m : ~15M base preset        | 256-hidden | deeper training")
    print("  c N : fit a specific parameter target, e.g. c 500k, c 12.5m")
    print("  ~   : profile post-decay training data and choose a workload-sized model")
    print("="*55)
    size_choice = input("Model size [4m/15m/c <number>/~, default=4m]: ").strip().lower() or "4m"

    # Keep preset architectures stable; custom sizing is a separate lane so a
    # future compatibility change for one preset does not silently alter custom
    # models (or vice versa). Plain custom numbers are interpreted as millions.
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
    if custom_target is not None:
        (MODEL_HIDDEN, MODEL_INTERMEDIATE, MODEL_LAYERS, MODEL_HEADS,
         MODEL_KV_HEADS, MODEL_TIE_EMBEDDINGS, estimated_params) = _custom_llama_dims(custom_target)
        target_m = custom_target / 1_000_000
        MODEL_SIZE_LABEL = f"CUSTOM {target_m:g}M"
        custom_slug = (f"{target_m:g}").replace(".", "p")
        out_dir = os.path.join(MODELS_DIR, f"hf_custom_{custom_slug}m_model")
        MAX_LENGTH = 512 if custom_target <= 8_000_000 else (1536 if custom_target <= 40_000_000 else 2048)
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
        MAX_LENGTH=512; EPOCHS=5; BATCH_SIZE=4; LR=5e-4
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
        MAX_LENGTH=512; EPOCHS=5; BATCH_SIZE=4; LR=5e-4
        out_dir=os.path.join(MODELS_DIR, "hf_4m_model")
        DEFAULT_MODE="10%w"; MODEL_SIZE_LABEL="4M"

    # A B-created blank model owns its requested checkpoint path. Size presets,
    # `c`, and `~` describe architecture, not identity, so they must not rename
    # a user-named model behind the selector's back.
    if MODEL_SEED_ID is not None:
        out_dir = MODEL_PATH
        print(f"  Named model output: {out_dir}")

    MODEL_CONTEXT_TOKENS = TRAINING_MODEL_CONTEXT_CFG

    write_text_view(
        "training", "BASE MODEL CONFIG",
        f"Size      : {MODEL_SIZE_LABEL}",
        f"Output    : {out_dir}",
        f"Max length: {MAX_LENGTH}",
        f"Epochs    : {EPOCHS}",
        f"LR        : {LR}",
        "Configuring decay mode...",
    )
    write_progress(2, "CONFIGURING")
    update_gui_chat("SYS", f"base training: {MODEL_SIZE_LABEL}")

    # ── Decay config ──────────────────────────────────────────────────────────
    print("\n" + "="*55)
    print("  CONFIGURE DATA DECAY INGESTION")
    print("="*55)
    print("  s / allc / allw / [N]c / [N]%c / [N]w / [N]%w")
    print("="*55)
    user_mode   = input(f"Decay mode [default: {DEFAULT_MODE}]: ").strip().lower() or DEFAULT_MODE
    decay_unit  = "single"; decay_value = 1; is_percentage = False
    m = re.match(r"^(\d+)(%?)(c|w)$", user_mode)
    if user_mode == "allc":
        decay_unit, decay_value, is_percentage = "char", 1, False
    elif user_mode == "allw":
        decay_unit, decay_value, is_percentage = "word", 1, False
    elif user_mode in ["s", "single"]:
        decay_unit = "single"
    elif m:
        v, pct, u  = m.groups()
        decay_value = int(v); is_percentage = (pct == "%")
        decay_unit  = "char" if u == "c" else "word"
    else:
        print("[!] Invalid. Defaulting to single scan.")

    # ── Corpus build ──────────────────────────────────────────────────────────
    corpus = semantic_memory_training_records()
    update_gui_chat("SYS", f"semantic records seeded: {len(corpus)}")

    seen = set()
    for folder in BASE_DATA_DIRS:
        if not os.path.isdir(folder):
            continue
        for fname in sorted(os.listdir(folder)):
            fpath = os.path.join(folder, fname)
            real  = os.path.realpath(fpath)
            if real in seen:
                continue
            seen.add(real)
            policy = classify_source_use(fpath, os.path.relpath(fpath, NOQ_DIR))
            source_rec = register_source_provenance(
                fpath, policy, logical_name=fname, source_origin="gpt2_base_training_scan"
            )
            if policy.get("mode") != "TRAIN":
                _write_reference_index(fpath, os.path.relpath(fpath, NOQ_DIR), policy)
                continue
            if fname.endswith((".txt", ".sh", ".py", ".cpp")):
                corpus.extend(generate_text_decay_records(
                    fpath, fname, decay_unit, decay_value, is_percentage))
            elif fname.lower().endswith((".png", ".jpg", ".jpeg", ".bmp")):
                corpus.extend(generate_pixel_decay_records(
                    fpath, fname, decay_unit, decay_value, is_percentage))

    if not corpus:
        corpus = ["User: Hello\nAssistant: System ready."]

    update_gui_chat("SYS", f"corpus: {len(corpus)} training records")
    print(f"\n  Total training records: {len(corpus)}")

    # ── Tokenizer ─────────────────────────────────────────────────────────────
    tokenizer_base = GPT2Tokenizer.from_pretrained("gpt2")
    tokenizer_base.pad_token        = tokenizer_base.eos_token
    tokenizer_base.model_max_length = MODEL_CONTEXT_TOKENS

    if custom_target is not None:
        # Refit against the tokenizer's FINAL vocabulary. Special-token additions
        # change embedding size, so this second pass is what makes `c <size>` a
        # real target rather than an estimate based on the stock GPT-2 vocab.
        (MODEL_HIDDEN, MODEL_INTERMEDIATE, MODEL_LAYERS, MODEL_HEADS,
         MODEL_KV_HEADS, MODEL_TIE_EMBEDDINGS, estimated_params) = _custom_llama_dims(custom_target, len(tokenizer_base))
        diff = estimated_params - custom_target
        pct = abs(diff) / custom_target * 100.0
        print(f"  Final tokenizer-aware fit: {estimated_params:,} params ({diff:+,}, {pct:.4f}% error) | vocab={len(tokenizer_base):,}")


    if adaptive_size:
        auto_target, workload_tokens, unique_token_ids, suggested_epochs = _profile_corpus_for_size(corpus, tokenizer_base)
        (MODEL_HIDDEN, MODEL_INTERMEDIATE, MODEL_LAYERS, MODEL_HEADS,
         MODEL_KV_HEADS, MODEL_TIE_EMBEDDINGS, estimated_params) = _custom_llama_dims(auto_target, len(tokenizer_base))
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
        corpus, tokenizer_base, "GPT21_BASE",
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
        tok = tokenizer_base(
            examples["text"], truncation=True,
            max_length=MAX_LENGTH, padding="max_length", verbose=False
        )
        tok["labels"] = [ids.copy() for ids in tok["input_ids"]]
        return tok

    if HF_DATASETS_AVAILABLE:
        ds = HFDataset.from_dict({"text": corpus}).map(
            tokenize_fn, batched=True, remove_columns=["text"]
        )
        ds.set_format(type="torch", columns=["input_ids", "attention_mask", "labels"])
        train_loader = DataLoader(ds, batch_size=BATCH_SIZE, shuffle=True)
    else:
        # Fallback: simple Dataset wrapper when HF datasets not installed
        class _SimpleDS(Dataset):
            def __init__(self, texts, tok, ml):
                self.data = []
                for t in texts:
                    enc = tok(t, truncation=True, max_length=ml,
                              padding="max_length", return_tensors="pt", verbose=False)
                    ids = enc["input_ids"].squeeze(0)
                    msk = enc["attention_mask"].squeeze(0)
                    self.data.append({"input_ids": ids, "attention_mask": msk,
                                      "labels": ids.clone()})
            def __len__(self):  return len(self.data)
            def __getitem__(self, i): return self.data[i]
        train_loader = DataLoader(
            _SimpleDS(corpus, tokenizer_base, MAX_LENGTH),
            batch_size=BATCH_SIZE, shuffle=True
        )

    # ── Model ─────────────────────────────────────────────────────────────────
    cfg = LlamaConfig(
        vocab_size             = len(tokenizer_base),
        hidden_size            = MODEL_HIDDEN,
        intermediate_size      = MODEL_INTERMEDIATE,
        num_hidden_layers      = MODEL_LAYERS,
        num_attention_heads    = MODEL_HEADS,
        num_key_value_heads    = MODEL_KV_HEADS,
        tie_word_embeddings    = MODEL_TIE_EMBEDDINGS,
        pad_token_id           = tokenizer_base.eos_token_id,
        bos_token_id           = tokenizer_base.eos_token_id,
        eos_token_id           = tokenizer_base.eos_token_id,
        max_position_embeddings = MODEL_CONTEXT_TOKENS,
    )
    if MODEL_RANDOM_SEED is not None:
        random.seed(MODEL_RANDOM_SEED)
        torch.manual_seed(MODEL_RANDOM_SEED)
        if torch.cuda.is_available():
            torch.cuda.manual_seed_all(MODEL_RANDOM_SEED)
        print(f"  Applying model seed/ID before initialization: {MODEL_SEED_ID} ({MODEL_RANDOM_SEED})")
    llama_model = LlamaForCausalLM(cfg)
    actual_params = sum(p.numel() for p in llama_model.parameters())
    print(f"  Instantiated parameters: {actual_params:,}")
    update_gui_chat("SYS", f"model parameters: {actual_params:,}")

    def _run_native():
        dev, backend = select_native_device()
        print(f"  Backend: {backend}")
        llama_model.to(dev)
        opt = torch.optim.AdamW(llama_model.parameters(), lr=LR)
        llama_model.train()
        for epoch in range(EPOCHS):
            total = 0.0; cnt = 0
            for batch in train_loader:
                ids  = batch["input_ids"].to(dev)
                msk  = batch["attention_mask"].to(dev)
                lbls = ids.clone()
                lbls[msk == 0] = -100          # mask padding from loss
                opt.zero_grad(set_to_none=True)
                loss = llama_model(input_ids=ids, attention_mask=msk, labels=lbls).loss
                loss.backward(); opt.step()
                total += loss.item(); cnt += 1
            avg  = total / max(1, cnt)
            pct  = int(((epoch + 1) / EPOCHS) * 95)
            print(f"  Epoch {epoch+1}/{EPOCHS} | Loss: {avg:.4f}")
            write_progress(pct, f"EPOCH {epoch+1}/{EPOCHS}")
            write_art(f"BASE {MODEL_SIZE_LABEL} TRAINING",
                      f"epoch: {epoch+1}/{EPOCHS}", f"loss: {avg:.4f}",
                      f"backend: {backend}", f"{pct}%")
        os.makedirs(out_dir, exist_ok=True)
        llama_model.save_pretrained(out_dir)
        tokenizer_base.save_pretrained(out_dir)
        _save_model_identity(out_dir)
        _verify_chat_discoverable_checkpoint(out_dir)
        finalize_training_continuity_session(
            training_continuity_session, "COMPLETE",
            {"backend": backend, "output_dir": out_dir}
        )
        write_progress(100, f"SAVED — {out_dir}")
        update_gui_chat("SYS", f"base model saved: {out_dir}")
        write_text_view("training", "TRAINING COMPLETE",
                        f"Model: {MODEL_SIZE_LABEL}", f"Saved: {out_dir}",
                        "Native PyTorch: primary path.",
                        "Accelerate: only when explicitly enabled.")
        print(f"\n[✓] Base model saved to '{out_dir}'")

    def _run_accelerate():
        try:
            from accelerate import Accelerator
        except ImportError:
            print("[!] Accelerate requested but not installed."); return False
        print("  [Accelerate fallback enabled]")
        acc  = Accelerator()
        opt  = torch.optim.AdamW(llama_model.parameters(), lr=LR)
        pm, po, pl = acc.prepare(llama_model, opt, train_loader)
        pm.train()
        for epoch in range(EPOCHS):
            total = 0.0; cnt = 0
            for batch in pl:
                ids  = batch["input_ids"]; msk = batch["attention_mask"]
                lbls = ids.clone(); lbls[msk == 0] = -100
                po.zero_grad(set_to_none=True)
                loss = pm(input_ids=ids, attention_mask=msk, labels=lbls).loss
                acc.backward(loss); po.step()
                total += loss.detach().float().item(); cnt += 1
            if acc.is_main_process:
                avg = total / max(1, cnt)
                print(f"  Epoch {epoch+1}/{EPOCHS} | Loss: {avg:.4f}")
                write_progress(int(((epoch+1)/EPOCHS)*95), f"ACCELERATE {epoch+1}/{EPOCHS}")
        if acc.is_main_process:
            os.makedirs(out_dir, exist_ok=True)
            acc.unwrap_model(pm).save_pretrained(out_dir)
            tokenizer_base.save_pretrained(out_dir)
            _save_model_identity(out_dir)
            _verify_chat_discoverable_checkpoint(out_dir)
            finalize_training_continuity_session(
                training_continuity_session, "COMPLETE",
                {"backend": "accelerate", "output_dir": out_dir}
            )
        acc.wait_for_everyone()
        return True

    if USE_ACCELERATE_FALLBACK:
        if not _run_accelerate():
            sys.exit(1)
    else:
        try:
            _run_native()
        except (KeyboardInterrupt, SystemExit):
            raise
        except Exception as exc:
            print(f"\n[!] Native training failed: {type(exc).__name__}: {exc}")
            print("[!] Exiting with code 42 so AItech.sh can offer Accelerate fallback.")
            sys.exit(NATIVE_FALLBACK_EXIT_CODE)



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
    Original knowledge engine training pipeline, unchanged.
    Runs a decay-configured GPT2 training pass over session.noq/data/alphabet/
    and saves the result to session.noq/models/hf_knowledge_model.
    """
    DEFAULT_MODE = "10%w"
    print("\n" + "="*55)
    print(" CONFIGURE DATA DECAY INGESTION (KNOWLEDGE ENGINE)")
    print("="*55)
    print("  s      : Single scan")
    print("  allc   : Character decay (step 1)")
    print("  [N]c   : Absolute character step")
    print("  [N]%c  : Percentage character step")
    print("  allw   : Word decay (step 1)")
    print("  [N]w   : Absolute word step")
    print("  [N]%w  : Percentage word step")
    print("="*55)
    user_mode  = input(f"Decay mode [default: {DEFAULT_MODE}]: ").strip().lower() or DEFAULT_MODE
    decay_unit = 'single'; decay_value = 1; is_percentage = False
    match = re.match(r'^(\d+)(%?)(c|w)$', user_mode)
    if user_mode == 'allc':
        decay_unit, decay_value, is_percentage = 'char', 1, False
    elif user_mode == 'allw':
        decay_unit, decay_value, is_percentage = 'word', 1, False
    elif user_mode in ['s', 'single']:
        decay_unit = 'single'
    elif match:
        val_str, pct_str, unit_str = match.groups()
        decay_value   = int(val_str)
        is_percentage = (pct_str == '%')
        decay_unit    = 'char' if unit_str == 'c' else 'word'
    else:
        print("[!] Invalid. Defaulting to 10%w.")
        decay_unit, decay_value, is_percentage = 'word', 10, True

    build_and_train_knowledge_engine(
        decay_unit=decay_unit, decay_value=decay_value, is_percentage=is_percentage
    )

def build_and_train_knowledge_engine(
    data_folder="session.noq/data/alphabet",
    output_dir="session.noq/models/hf_knowledge_model",
    epochs=3,
    decay_unit='word',
    decay_value=10,
    is_percentage=True,
):
    print("\n--- Initializing Multi-Bank Knowledge Engine ---")
    update_gui_stats(5, "INITIALIZING", "Building tokenizer and semantic datasets...")

    tokenizer = GPT2Tokenizer.from_pretrained("gpt2")
    tokenizer.add_special_tokens({
        'additional_special_tokens': SPECIAL_TOKENS,
        'pad_token': '<|endoftext|>'
    })

    raw_samples = [
        "<|dict|> WORD: SYNTHESIZE | POS: [verb] | DEF: Combine ideas. <|endoftext|>"
    ]
    raw_samples.extend(semantic_memory_training_records())
    raw_samples.extend(parse_weight_ledger_for_training())

    # AutoKernel(71)-AbacusAI: synchronized abilities with the Llama trainer
    # (Darek: "GPT21 should have syncronized abilities, even if the
    # implementation to enable those features differ").  GPT21 keeps its own
    # four-folder scan below; on top of it the same Learning Configuration,
    # self-knowledge, SourceRecord/admission, layer weights, derived book maps,
    # relationships, ROOT mix-back, checkpoint/validation and stamp are applied.
    learning_cfg = load_learning_configuration()
    print(f"  Learning Configuration: {learning_cfg.get('_path') or 'not found (defaults)'} | "
          f"fingerprint {learning_configuration_fingerprint(learning_cfg)}")
    source_registry = _load_source_registry()
    relation_store = _load_relations()
    root_records = []
    self_records, self_source = self_knowledge_records(learning_cfg, source_registry, relation_store)
    seen_paths = set()
    if self_records:
        raw_samples[0:0] = self_records          # AutoKernel.sh first ("know itself first")
        root_records.extend(self_records)
        seen_paths.add(os.path.realpath(self_source["path"]))
    interactions = interaction_text()
    map_counts = {"documents": 0, "records": 0, "max_depth": 0, "skipped_nested": 0}

    scan_dirs = [data_folder, MEMORY_DIR, DATAS_DIR, VIRTUAL_DIR]
    for folder in scan_dirs:
        if not os.path.isdir(folder):
            continue
        for fname in sorted(os.listdir(folder)):
            path = os.path.join(folder, fname)
            real = os.path.realpath(path)
            if real in seen_paths:
                continue
            seen_paths.add(real)
            if os.path.basename(path) == os.path.basename(MEMORY_WEIGHTS_PATH):
                continue
            policy = classify_source_use(path, os.path.relpath(path, NOQ_DIR))
            source_rec = register_source_provenance(
                path, policy, logical_name=fname, source_origin="gpt2_knowledge_training_scan"
            )
            if policy.get("mode") != "TRAIN":
                _write_reference_index(path, os.path.relpath(path, NOQ_DIR), policy)
                continue
            # AutoKernel(71)-AbacusAI: same admission/SourceRecord as Llama.
            if not os.path.isfile(path):
                continue
            relpath = _training_relpath(path)
            admission = training_admission(path, relpath, policy, learning_cfg)
            if admission[0] == "SKIPPED":          # mode.nested=Off
                map_counts["skipped_nested"] += 1
                continue
            source_record = make_source_record(path, relpath, policy, admission)
            source_registry.setdefault("records", {}).setdefault(
                source_record["source_id"], {"source_id": source_record["source_id"], "last_path": real}
            )["source_record"] = source_record
            record_relationship(source_record["title"], "IS_SOURCE_TYPE", source_record["source_type"],
                                source_record["namespace"], "OBSERVED", [source_record["source_id"]],
                                "classified during GPT21 training intake", data=relation_store)
            # AutoKernel(71)-AbacusAI: growing derived maps (book mode).
            if wants_book_maps(path, source_record, learning_cfg):
                map_recs, map_depth = book_map_records(path, source_record, learning_cfg,
                                                       relation_store, interactions)
                if map_recs:
                    raw_samples.extend(namespaced_records(map_recs, source_record, learning_cfg))
                    map_counts["documents"] += 1
                    map_counts["records"] += len(map_recs)
                    map_counts["max_depth"] = max(map_counts["max_depth"], map_depth)
            if admission[0] != "CONTENT":
                raw_samples.append(generate_withheld_record(relpath, source_record))
                continue
            if fname.endswith((".txt", ".sh", ".py", ".cpp")):
                # AutoKernel(71)-AbacusAI: layer weight + namespace, as in Llama.
                scoped = namespaced_records(generate_text_decay_records(
                    path, fname, decay_unit, decay_value, is_percentage), source_record, learning_cfg)
                raw_samples.extend(scoped)
                if source_record["layer"] == "ROOT":
                    root_records.extend(scoped)
            elif fname.lower().endswith((".png", ".jpg", ".jpeg", ".bmp")):
                raw_samples.extend(namespaced_records(generate_pixel_decay_records(
                    path, fname, decay_unit, decay_value, is_percentage), source_record, learning_cfg))
    # AutoKernel(71)-AbacusAI: relationships + ROOT mix-back, as in Llama.
    _save_source_registry(source_registry)
    _save_relations(relation_store)
    raw_samples.extend(relationship_training_records())
    raw_samples.extend(root_mix_records(root_records, learning_cfg, 0))
    print(f"  Self-knowledge records={len(self_records)} | derived maps: {map_counts['documents']} documents, "
          f"{map_counts['records']} map records, deepest level {map_counts['max_depth']} | "
          f"nested projects skipped={map_counts['skipped_nested']}")

    decay_mode_label = (
        "allc" if decay_unit == "char" and decay_value == 1 and not is_percentage else
        "allw" if decay_unit == "word" and decay_value == 1 and not is_percentage else
        (f"{decay_value}{'%' if is_percentage else ''}{'c' if decay_unit == 'char' else 'w'}"
         if decay_unit in ("char", "word") else "single")
    )
    raw_samples, knowledge_continuity_session = prepare_hierarchical_training_corpus(
        raw_samples, tokenizer, "GPT21_KNOWLEDGE",
        logical_window_tokens=min(TRAINING_MODEL_CONTEXT_CFG, 8192),
        batch_window_tokens=2048,
        decay_mode=decay_mode_label,
    )
    print(
        f"  [Continuity] knowledge prepared={len(raw_samples):,} | "
        f"oversized={knowledge_continuity_session.get('oversized_records_translated',0)} | "
        f"parents={knowledge_continuity_session.get('logical_parent_count',0)} | "
        f"windows={knowledge_continuity_session.get('neural_window_count',0)}"
    )
    # generate_text_decay_records already applied the selected decay. The
    # hierarchy records are final bounded observations, so do not decay again.
    dataset    = DecayDataset(raw_samples, tokenizer, 2048, 'single', 1, False)
    dataloader = DataLoader(dataset, batch_size=4, shuffle=True)

    config = GPT2Config(
        vocab_size=len(tokenizer), n_positions=2048, n_ctx=2048,
        n_embd=288, n_layer=6, n_head=6
    )
    model = GPT2LMHeadModel(config)
    model.resize_token_embeddings(len(tokenizer))
    inject_tokenizer_patches(tokenizer, model)

    device = _autokernel_select_torch_device("Trainer / Knowledge Engine")
    model.to(device)
    optimizer = AdamW(model.parameters(), lr=5e-4)
    print(f"[*] Training on {device.type.upper()} | Samples: {len(dataset)} | Epochs: {epochs}")

    model.train()
    for epoch in range(epochs):
        total_loss = 0.0; batch_count = 0
        for batch in dataloader:
            batch      = batch.to(device)
            loss       = model(batch, labels=batch).loss
            optimizer.zero_grad(set_to_none=True)
            loss.backward()
            optimizer.step()
            total_loss += loss.item(); batch_count += 1
        avg_loss = total_loss / max(1, batch_count)
        pct      = int(((epoch + 1) / epochs) * 95)
        print(f"Epoch {epoch+1}/{epochs} | Avg Loss: {avg_loss:.4f}")
        update_gui_stats(pct, f"EPOCH {epoch+1}/{epochs}", f"Loss: {avg_loss:.4f}")

    root_ckpt = root_checkpoint(output_dir)  # AutoKernel(71)-AbacusAI: ROOT checkpoint (synced with Llama)
    os.makedirs(output_dir, exist_ok=True)
    model.save_pretrained(output_dir)
    tokenizer.save_pretrained(output_dir)
    # AutoKernel(71)-AbacusAI: ROOT validation/rollback + Learning Configuration stamp.
    root_report = root_validation_guard(output_dir, root_ckpt, root_records, learning_cfg)
    stamp_model_learning_configuration(output_dir, learning_cfg, {"root_validation": root_report.get("result")})
    note_training_store(output_dir, "knowledge model and tokenizer", "persist trained knowledge engine")
    finalize_training_continuity_session(
        knowledge_continuity_session, "COMPLETE",
        {"backend": device.type, "output_dir": output_dir, "epochs": epochs}
    )
    update_gui_stats(100, "TRAINING COMPLETE", f"Saved: {output_dir}")
    print(f"\n[✓] Knowledge Engine saved to '{output_dir}'")

# =============================================================================
# CHAT MODE — Interactive session using the knowledge engine model
# =============================================================================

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

# =============================================================================
# PHASE 2 & 3: AUTONOMIC ROUTING & ACTION SURFACE
# =============================================================================
def process_autonomic_cache_routing(generated_text: str):
    """Scans the model's output stream for L2/L3 hardware cache routing tags."""
    l2_matches = re.findall(r"<L2_ROUTE>(.*?)</L2_ROUTE>", generated_text, re.DOTALL)
    for thought in l2_matches:
        if thought.strip():
            filename = L2_NPU / f"self_reflection_{int(time.time()*1000)}.txt"
            filename.write_text(thought.strip(), encoding="utf-8")
            print(f"\n\033[1;35m[🧠 Subconscious Routed {len(thought)} chars to L2 NPU]\033[0m")
            
    if "<L3_HALT>" in generated_text:
        clutch_file = L3_CPU / "kqkkqq.txt"
        clutch_file.write_text("[axed]\nMODEL SELF-INVOKED HALT: Cognitive overload.", encoding="utf-8")
        print("\n\033[1;31m[⚙️ Model engaged L3 CPU Clutch. Entering forced resting state.]\033[0m")

    cleaned = re.sub(r"<L2_ROUTE>.*?</L2_ROUTE>", "", generated_text, flags=re.DOTALL)
    cleaned = cleaned.replace("<L3_HALT>", "")
    return cleaned.strip()

def _action_consent(summary_lines, question):
    print("\n\033[1;33m[Action Request]\033[0m")
    for line in summary_lines: print(f"    {line}")
    try:
        sys.stdout.write(f"  {question} [y/N] ")
        sys.stdout.flush()
        answer = input("").strip().lower()
    except: return False
    return answer in ("y", "yes")

def parse_aitech_commands(response, model_name="KE"):
    calls = re.findall(r'<aitech\s+tool="([^"]+)"\s*>', response, re.IGNORECASE)
    if not calls: return False
    lines = [f"{model_name} is requesting its own tooling:"]
    for tool in calls: lines.append(f"  {tool}")
    if not _action_consent(lines, "Run these self-tools?"): return True
    for tool in calls:
        print(execute_plugin(tool))
    return True

def parse_exec_commands(response, model_name="KE"):
    calls = re.findall(r'<exec\s+dir="([^"]*)"\s*>\s*(.*?)\s*</exec>', response, re.DOTALL | re.IGNORECASE)
    if not calls: return False
    approved = []
    for directory, command in calls:
        target = os.path.abspath(directory.strip() or ".")
        if confirm_external_write(target, f"run command: {command[:60]}"):
            approved.append((target, command.strip()))
    if not approved: return True
    lines = [f"{model_name} requesting execution:"]
    for tgt, cmd in approved: lines.append(f"  in {tgt}: {cmd[:60]}")
    if not _action_consent(lines, "Execute?"): return True
    for tgt, cmd in approved:
        try:
            res = subprocess.run(cmd, shell=True, cwd=tgt, capture_output=True, text=True, timeout=120)
            if res.stdout: print(f"  [stdout]\n{res.stdout.strip()}")
            if res.stderr: print(f"  [stderr]\n{res.stderr.strip()}")
        except Exception as e: print(f"  [exec failed] {e}")
    return True

def parse_note_commands(response, model_name="KE"):
    notes = re.findall(r'<note\s+topic="([^"]+)"\s*>(.*?)</note>', response, re.DOTALL | re.IGNORECASE)
    if not notes: return False
    for topic, body in notes:
        safe = re.sub(r"[^A-Za-z0-9._-]+", "_", topic.strip()).strip("_")[:80] or "note"
        dest = os.path.join(INT_BOOKS_DIR, f"{safe}(note).txt")
        try:
            os.makedirs(INT_BOOKS_DIR, exist_ok=True)
            with open(dest, "a", encoding="utf-8") as fh:
                fh.write(f"\n[NOTE | topic: {topic.strip()}]\n{body.strip()}\n[/NOTE]\n")
            print(f"\n[Internal Note] Recorded: {os.path.basename(dest)}")
        except: pass
    return True

def parse_daemon_queries(response, model_name="KE"):
    queries = re.findall(r'<daemon\s+query="([^"]+)"\s*>', response, re.IGNORECASE)
    commands = re.findall(r'<daemon\s+cmd="([^"]+)"\s*>', response, re.IGNORECASE)
    if not queries and not commands: return False
    sources = {
        "predictions": os.path.join(GPU_DIR, "predictions.txt"),
        "clutch": os.path.join(CPU_DIR, "kqkkqq.txt"),
        "computations": os.path.join(SYSTEM_DIR, "computations.txt"),
    }
    for q in queries:
        key = q.strip().lower()
        path = sources.get(key)
        if path and os.path.isfile(path):
            print(f"\n[Daemon: {key}]\n{open(path).read().strip()[:1200]}")
    if commands:
        lines = [f"{model_name} is requesting daemon signals:"] + [f"  {c.strip()}" for c in commands]
        if _action_consent(lines, "Signal the daemon?"):
            for c in commands:
                marker = os.path.join(SYSTEM_DIR, f"{re.sub(r'[^A-Za-z0-9._-]+', '_', c.strip())[:60]}.request")
                try:
                    os.makedirs(SYSTEM_DIR, exist_ok=True)
                    open(marker, "w").write(str(time.time()))
                    print(f"  [signalled] {os.path.basename(marker)}")
                except: pass
    return True
    
def parse_markdown_fallback(response, model_name="KE"):
    blocks = re.findall(r'```(python|bash|sh|c|cpp|yaml|json|txt|text|md|markdown|html|js|css)\s*\n(.*?)\n```', response, re.DOTALL | re.IGNORECASE)
    if not blocks: return False
    lines = [f"{model_name} produced content without workspace tags:"]
    for lang, body in blocks: lines.append(f"  {lang} block, {len(body)} chars")
    if not _action_consent(lines, "Save these blocks?"): return True
    for idx, (lang, body) in enumerate(blocks, 1):
        dest = os.path.join(GENERATED_INTAKE_DIR, f"untagged_{int(time.time())}_{idx}.txt")
        try:
            os.makedirs(GENERATED_INTAKE_DIR, exist_ok=True)
            open(dest, "w").write(body.strip() + "\n")
            print(f"  [saved] {os.path.basename(dest)}")
        except: pass
    return True

def parse_and_execute_actions(response, model_name="KE"):
    handled = False
    for dispatch in (parse_aitech_commands, parse_exec_commands, parse_note_commands, parse_daemon_queries):
        try: handled = dispatch(response, model_name) or handled
        except Exception as e: print(f"[Action] {dispatch.__name__} failed: {e}")
    if not handled:
        try: handled = parse_markdown_fallback(response, model_name) or handled
        except: pass
    return handled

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



def run_chat_mode():
    publish_ai_state("STAGE", "CHAT")
    publish_ai_state("ACTIVITY", "WAITING")
    publish_ai_behavior("normal")
    """
    Runs a full interactive chat session using the GPT2 knowledge engine.

    Mirrors chat_and_display_interactivev3.py in functionality:
      - All economy commands (point, sp, si, wake, ce, auto, cnsl …)
      - Swap pager, memory controller, CPU clutch monitor
      - PonderEngine background thread (pondering + wake:qwen)
      - DaemonEngine IPC on port 5678
      - Live training after each response
      - Triage scan, gentext writes, collision ledger logging
      - Modality output (image, audio, video, text)
      - Full display protocol (asciiart, textart, chatart)

    Key difference from chat_and_display:
      The model is GPT2 (knowledge engine) rather than Llama (base model).
      GPT2 uses a 512-position context optimised for factual recall from the
      semantic memory files it was trained on. The Llama base model is better
      for open-ended conversation; the knowledge engine is better for structured
      fact retrieval and memory-routing tasks.

    Selecting this mode at startup does not affect the model files — you can
    switch between the two engines freely by choosing which script to run.
    """

    # ── MODEL LOAD ──────────────────────────────────────────────────────────
    print("\n" + "="*60)
    print("  KNOWLEDGE ENGINE — CHAT MODE")
    print("="*60)

    global MODEL_DIR
    detected_models = _scan_knowledge_models()
    selected_model = _select_knowledge_model_interactive(detected_models)
    if not selected_model:
        print("  Knowledge-model selection cancelled.")
        return
    MODEL_DIR = selected_model

    print(f"  Loading: {MODEL_DIR}")
    tokenizer = GPT2Tokenizer.from_pretrained(MODEL_DIR)
    tokenizer.pad_token = tokenizer.eos_token
    model     = GPT2LMHeadModel.from_pretrained(MODEL_DIR)
    inject_tokenizer_patches(tokenizer, model)

    device = _autokernel_select_torch_device("Trainer / Knowledge Engine")
    model.to(device)
    optimizer = AdamW(model.parameters(), lr=5e-4)
    print(f"  Device: {device.type.upper()}")

    # GPT2's positional embedding table is a hard neural limit. Keep it
    # separate from the larger logical/session context used for memory routing.
    _position_candidates = []
    for _attr in ("n_positions", "n_ctx", "max_position_embeddings"):
        try:
            _value = int(getattr(model.config, _attr, 0) or 0)
        except Exception:
            _value = 0
        if _value > 0:
            _position_candidates.append(_value)
    try:
        _tok_limit = int(getattr(tokenizer, "model_max_length", 0) or 0)
    except Exception:
        _tok_limit = 0
    if 0 < _tok_limit < 1_000_000:
        _position_candidates.append(_tok_limit)
    neural_position_limit = min(_position_candidates) if _position_candidates else 2048

    def encode_chat_generation_prompt(prompt_text, max_new_tokens):
        """
        Encode one GPT2 generation prefill inside the checkpoint's actual
        positional capacity while preserving the newest/rightmost context.
        """
        reserve = max(1, int(max_new_tokens)) + 1
        input_budget = max(1, neural_position_limit - reserve)
        encoded = tokenizer(
            str(prompt_text), return_tensors="pt",
            add_special_tokens=False, truncation=False, verbose=False
        )
        input_len = int(encoded["input_ids"].shape[1])
        if input_len > input_budget:
            for _key, _value in list(encoded.items()):
                try:
                    if getattr(_value, "ndim", 0) >= 2 and _value.shape[1] == input_len:
                        encoded[_key] = _value[:, -input_budget:]
                except Exception:
                    pass
        return encoded.to(device)

    print(f"  Neural position limit: {neural_position_limit}")
    print("="*60 + "\n")

    # ── ECONOMY & STATE ──────────────────────────────────────────────────────
    state_data = {
        "confidence": {}, "silence_points": 0, "neutral_points": 0.0,
        "speak_points": 0, "no_points": 0, "yes_points": 0,
        "hm_points": 0, "thought_seconds": 0, "context_size": 2048
    }
    if os.path.exists(CONF_LOG):
        try:
            with open(CONF_LOG, "r", encoding="utf-8") as f:
                loaded = json.load(f)
                if "confidence" in loaded:
                    state_data.update(loaded)
        except Exception:
            pass

    confidence_map  = state_data.get("confidence", {})
    silence_points  = state_data.get("silence_points", 0)
    neutral_points  = float(state_data.get("neutral_points", 0.0))
    speak_points    = state_data.get("speak_points", 0)
    no_points       = state_data.get("no_points", 0)
    yes_points      = state_data.get("yes_points", 0)
    hm_points       = state_data.get("hm_points", 0)
    thought_seconds = state_data.get("thought_seconds", 0)
    context_size    = state_data.get("context_size", 2048)
    print(f"  Logical context: {context_size} | Neural GPT2 positions: {neural_position_limit}")
    resource_multiplier = 1.0
    current_mode    = "normal"
    mode_history    = ["normal"]
    is_ponder_paused = False
    theory_weights  = {}
    auto_timer_end  = 0.0
    swap_token_counter = 0
    eos_history     = deque(maxlen=10)
    last_prompt     = ""
    last_response   = ""
    last_activity   = time.time()
    session_history, memory_manifest = load_goddess_memory_context(context_size * 6)
    register_peer_engine("GPT2", {
        "model_family": "GPT2",
        "default_strengths": ["local_sequence_prediction", "lexical_patterning", "compact_recall"],
        "shared_roles": ["semantic_intent", "lexical_selection", "secondary_review", "prosody_planning"],
    })

    if os.path.exists(THEORY_JSON):
        try:
            with open(THEORY_JSON, "r", encoding="utf-8") as f:
                theory_weights = json.load(f)
        except Exception:
            pass

    def save_state():
        state_data["confidence"]      = confidence_map
        state_data["silence_points"]  = silence_points
        state_data["neutral_points"]  = neutral_points
        state_data["speak_points"]    = speak_points
        state_data["no_points"]       = no_points
        state_data["yes_points"]      = yes_points
        state_data["hm_points"]       = hm_points
        state_data["thought_seconds"] = thought_seconds
        state_data["context_size"]    = context_size
        with open(CONF_LOG, "w", encoding="utf-8") as f:
            json.dump(state_data, f, indent=2)

    def save_theory():
        with open(THEORY_JSON, "w", encoding="utf-8") as f:
            json.dump(theory_weights, f, indent=2)

    # ── SWAP PAGER ───────────────────────────────────────────────────────────
    def dynamic_pager():
        nonlocal session_history, swap_token_counter
        tokens    = tokenizer.encode(session_history, add_special_tokens=False)
        ram_usage = len(tokens)
        if ram_usage > context_size:
            excess          = ram_usage - context_size
            paged_out       = tokens[:excess]
            retained        = tokens[excess:]
            session_history = tokenizer.decode(retained)
            with open(SWAP_FILE, "a", encoding="utf-8") as f:
                for tid in paged_out:
                    tok = tokenizer.decode([tid]).replace('\n', '↵').strip() or "[SPACE]"
                    f.write(f"[{tok}] ")
                    swap_token_counter += 1
                    if swap_token_counter >= 4:
                        f.write("\n"); swap_token_counter = 0

    def memory_controller(user_input_text):
        nonlocal session_history
        if not os.path.exists(SWAP_FILE):
            return
        tokens    = tokenizer.encode(session_history, add_special_tokens=False)
        free      = context_size - len(tokens)
        if free <= 20:
            return
        keywords = set(re.findall(r'\b[a-zA-Z]{5,}\b', user_input_text.lower()))
        if not keywords:
            return
        try:
            with open(SWAP_FILE, "r", encoding="utf-8") as f:
                swap_content = f.read()
            found = [k for k in keywords if k in swap_content.lower()]
            if not found:
                return
            swap_tokens = re.findall(r'\[(.*?)\]', swap_content)
            for i in range(len(swap_tokens) - 1, -1, -1):
                if any(k in swap_tokens[i].lower() for k in found):
                    pull   = swap_tokens[max(0, i-50):i+50]
                    remain = swap_tokens[:max(0, i-50)] + swap_tokens[i+50:]
                    recovered = "".join(t.replace('↵', '\n') for t in pull)
                    session_history = f"\n[PAGE FAULT: '{found[0]}']\n{recovered}\n" + session_history
                    with open(SWAP_FILE, "w", encoding="utf-8") as f:
                        cnt = 0
                        for t in remain:
                            f.write(f"[{t}] "); cnt += 1
                            if cnt >= 4: f.write("\n"); cnt = 0
                    break
        except Exception:
            pass

    def check_cpu_clutch():
        ledger = os.path.join(CPU_DIR, "kqkkqq.txt")
        if not os.path.exists(ledger):
            return
        try:
            with open(ledger, "r", encoding="utf-8") as f:
                if "[axed]" in f.read():
                    sys.stdout.write("\r\033[K\n[!] CPU CLUTCH: [axed]. Pondering suspended.\n")
                    sys.stdout.flush()
        except Exception:
            pass

    # ── PING QWEN ────────────────────────────────────────────────────────────
    def ping_qwen(prompt_text):
        self_reference = get_aitech_self_source_reference(prompt_text, max_chars=6000)
        if self_reference:
            prompt_text = (
                "[CURRENT AItech self-source reference; authority for this running revision]\n"
                + self_reference + "\n[/CURRENT AItech self-source reference]\nUser question: " + str(prompt_text)
            )
        prompt_text = (
            "Preserve source identity. If you relay/consult an online LLM, append "
            "<AItechRemoteSource> lines for REMOTE_PROVIDER, REMOTE_MODEL, REMOTE_VERSION "
            "and REMOTE_RESPONSE_ID when known; do not invent unknown identifiers.\n" + str(prompt_text)
        )
        daemons = [
            {"name": "KoboldCpp", "host": "127.0.0.1", "port": 5001, "path": "/api/v1/generate",
             "payload": {"prompt": prompt_text, "max_length": 200, "temperature": 0.7},
             "extract": lambda r: r["results"][0]["text"].strip()},
            {"name": "Ollama", "host": "127.0.0.1", "port": 11434, "path": "/api/generate",
             "payload": {"model": QWEN_MODEL_NAME_CFG, "prompt": prompt_text,
                         "stream": False, "raw": True},
             "extract": lambda r: r.get("response", "").strip()},
        ]
        for d in daemons:
            with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
                s.settimeout(0.1)
                if s.connect_ex((d["host"], d["port"])) == 0:
                    try:
                        req = urllib.request.Request(
                            f"http://{d['host']}:{d['port']}{d['path']}",
                            data=json.dumps(d["payload"]).encode(),
                            headers={"Content-Type": "application/json"}
                        )
                        with urllib.request.urlopen(req, timeout=QWEN_HTTP_TIMEOUT_CFG) as resp:
                            result = json.loads(resp.read().decode())
                        reply = d["extract"](result)
                        if reply:
                            identity = ensure_qwen_source_identity(d, result)
                            clean_reply, remote = _extract_remote_model_provenance(reply)
                            record_qwen_observation(identity, clean_reply, remote)
                            return clean_reply
                    except Exception:
                        continue
        return "[Qwen offline]"

    # ── PONDER ENGINE ────────────────────────────────────────────────────────
    class PonderEngine(threading.Thread):
        def __init__(self):
            super().__init__(daemon=True)
            self.is_pondering  = False
            self.wake_mode     = False
            self.interest      = 0.5

        def run(self):
            while True:
                time.sleep(1)
                if is_ponder_paused:
                    continue
                active = self.wake_mode or current_mode in ["be", "ce", "auto"]
                idle   = time.time() - last_activity > (60.0 - self.interest * 30.0)
                if active or idle:
                    self.is_pondering = True
                    if current_mode == "wake: qwen":
                        self.generate_qwen_consult()
                    else:
                        # BE = BASIC ENGINE: bare training-shaped prompt.
                        # CE = COMPLETE / CHAT ENGINE: the same cycle assembled
                        # through the chat-compatibility context.
                        self.do_ponder(chat_compat=(current_mode == "ce"))
                    self.is_pondering = False
                    if active:
                        time.sleep(1.0)
                    else:
                        time.sleep(max(15.0, 60.0 - self.interest * 45.0))

        def do_ponder(self, chat_compat=False):
            # chat_compat=False is BE, the basic engine cycle exactly as it was.
            # chat_compat=True is CE, the same cycle with a chat-shaped prompt
            # built from the interpretation scaffold, input registers, cache
            # state and any dropped-source notebook the text touches. Every
            # piece is optional: if a context source is missing or fails, CE
            # degrades toward BE rather than stopping the loop.
            nonlocal session_history
            base    = last_prompt if last_prompt else "what is the nature of aengloria"
            mutated = list(base)
            if len(mutated) > 3:
                mutated[random.randint(0, len(mutated)-1)] = random.choice('abcdefghijklmnopqrstuvwxyz')
            mutated = "".join(mutated)
            chat_directive = ""
            if chat_compat:
                pieces = []
                for producer in (
                    lambda: build_interpretation_scaffold(base),
                    lambda: build_input_register_state(base),
                    lambda: source_notebook_context_for_prompt(base, max_chars=700),
                    lambda: get_aitech_self_source_reference(base, max_chars=700),
                ):
                    try:
                        piece = producer()
                    except Exception:
                        piece = ""
                    if piece:
                        pieces.append(str(piece).strip())
                if pieces:
                    chat_directive = "\n".join(pieces)[:1800] + "\n"
            model.eval()
            with torch.no_grad():
                b_in = encode_chat_generation_prompt(f"{chat_directive}User: {base}\nAssistant:", 15)
                b_out = model.generate(**b_in, max_new_tokens=15,
                                       pad_token_id=tokenizer.eos_token_id,
                                       do_sample=True, temperature=0.7)
                b_text = tokenizer.decode(b_out[0][b_in['input_ids'].shape[1]:],
                                          skip_special_tokens=True).strip()
                m_in = encode_chat_generation_prompt(f"{chat_directive}User: {mutated}\nAssistant:", 15)
                m_out = model.generate(**m_in, max_new_tokens=15,
                                       pad_token_id=tokenizer.eos_token_id,
                                       do_sample=True, temperature=0.7)
                m_text = tokenizer.decode(m_out[0][m_in['input_ids'].shape[1]:],
                                          skip_special_tokens=True).strip()
            self.interest = 1.0 - difflib.SequenceMatcher(None, b_text, m_text).ratio()
            sys.stdout.write(f"\r\033[K[amdream] {mutated[:20]} -> {m_text[:40]} "
                             f"[Interest:{self.interest:.2f}]\n")
            sys.stdout.flush()
            log = (f"[{time.strftime('%Y-%m-%dT%H:%M:%S')}] PONDER\n"
                   f"  Base: '{base}' -> '{b_text}'\n"
                   f"  Mutated: '{mutated}' -> '{m_text}'\n"
                   f"  Interest: {self.interest:.4f}\n\n")
            append_memory_file(AMDREAM_TXT, log, what="ponder cycle", why="amdream owns ponder history")
            update_gui_chat("SYS", f"Ponder interest={self.interest:.2f}")

        def generate_qwen_consult(self):
            nonlocal session_history
            model.eval()
            t_in = encode_chat_generation_prompt(
                "User: Generate a short abstract question.\nAssistant:", 30
            )
            with torch.no_grad():
                t_out = model.generate(**t_in, max_new_tokens=30,
                                       pad_token_id=tokenizer.eos_token_id,
                                       do_sample=True, temperature=0.85)
            thought = tokenizer.decode(t_out[0][t_in['input_ids'].shape[1]:],
                                       skip_special_tokens=True).strip()
            if not thought:
                return
            sys.stdout.write(f"\r\033[K[KE->Qwen] {thought[:50]}...\n")
            source_reference = _recent_source_notebook_reference(max_chars=1600)
            qwen_prompt = (source_reference + "\n" + thought) if source_reference else thought
            qwen_reply = ping_qwen(qwen_prompt)
            _append_qwen_source_interpretation(qwen_reply, thought)
            sys.stdout.write(f"[Qwen->KE] {qwen_reply}\n")
            sys.stdout.flush()
            log = (f"\n[{time.strftime('%Y-%m-%dT%H:%M:%S')}] "
                   f"KE: {thought}\nQwen: {qwen_reply}\n")
            session_history += log
            append_memory_file(CHAT_LOG, log,
                                what="inception exchange", why="journal owns interactions")
            update_gui_chat("QWEN", qwen_reply)

    from http.server import BaseHTTPRequestHandler, HTTPServer

    class MouthHandler(BaseHTTPRequestHandler):
        def do_POST(self):
            global session_history
            if self.path == "/api/v1/generate":
                content_length = int(self.headers['Content-Length'])
                req = json.loads(self.rfile.read(content_length).decode('utf-8'))
                prompt = req.get("prompt", "").strip()

                sys.stdout.write(f"\r\033[K\n[Nervous System] Headset receiving stream:\n\033[1;35m[Ears] > {prompt}\033[0m\n")
                inputs = encode_chat_generation_prompt(f"User: {prompt}\nAssistant:", 150)
                model.eval()
                with torch.no_grad():
                    out = model.generate(**inputs, max_new_tokens=150, pad_token_id=tokenizer.eos_token_id, do_sample=True, temperature=0.75)
                response = tokenizer.decode(out[0][inputs['input_ids'].shape[1]:], skip_special_tokens=True).strip()

                interaction_log = f"\n[{time.strftime('%Y-%m-%dT%H:%M:%S')}] User (Headset): {prompt}\nAssistant: {response}\n"
                session_history += interaction_log
                update_gui_chat("EARS", prompt)
                update_gui_chat("MOUTH", response)

                self.send_response(200)
                self.send_header('Content-type', 'application/json')
                self.end_headers()
                self.wfile.write(json.dumps({"results": [{"text": response}]}).encode('utf-8'))

    class MouthEngine(threading.Thread):
        def __init__(self, host="127.0.0.1", port=6776):
            super().__init__(daemon=True)
            self.host, self.port = host, port
        def run(self):
            try: HTTPServer((self.host, self.port), MouthHandler).serve_forever()
            except: pass

    class LeftEarEngine(threading.Thread):
        def __init__(self, host="127.0.0.1", port=6556):
            super().__init__(daemon=True)
            self.host, self.port = host, port
        def run(self):
            srv = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
            srv.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
            try:
                srv.bind((self.host, self.port)); srv.listen(5)
                while True:
                    client, _ = srv.accept()
                    threading.Thread(target=self.handle, args=(client,), daemon=True).start()
            except: pass
            
        def handle(self, client):
            global session_history
            try:
                data = client.recv(65536).decode("utf-8", errors="ignore").strip()
                if not data: return
                
                inputs = encode_chat_generation_prompt(f"User: {data}\nAssistant:", 150)
                model.eval()
                with torch.no_grad():
                    out = model.generate(**inputs, max_new_tokens=150, pad_token_id=tokenizer.eos_token_id, do_sample=True, temperature=0.75)
                response = tokenizer.decode(out[0][inputs['input_ids'].shape[1]:], skip_special_tokens=True).strip()
                
                session_history += f"\n[{time.strftime('%Y-%m-%dT%H:%M:%S')}] User (Left Ear): {data}\nAssistant: {response}\n"
                update_gui_chat("L-EAR", data)
                update_gui_chat("MOUTH", response)
            except: pass
            finally: client.close()

    class RightEarEngine(threading.Thread):
        def __init__(self, host="127.0.0.1", port=6556):
            super().__init__(daemon=True)
            self.host, self.port = host, port
        def run(self):
            srv = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
            try:
                srv.bind((self.host, self.port))
                while True:
                    data, _ = srv.recvfrom(65536)
                    decoded = data.decode("utf-8", errors="ignore").strip()
                    if not decoded: continue
                    
                    inputs = encode_chat_generation_prompt(f"User: {decoded}\nAssistant:", 150)
                    model.eval()
                    with torch.no_grad():
                        out = model.generate(**inputs, max_new_tokens=150, pad_token_id=tokenizer.eos_token_id, do_sample=True, temperature=0.75)
                    response = tokenizer.decode(out[0][inputs['input_ids'].shape[1]:], skip_special_tokens=True).strip()
                    
                    session_history += f"\n[{time.strftime('%Y-%m-%dT%H:%M:%S')}] User (Right Ear): {decoded}\nAssistant: {response}\n"
                    update_gui_chat("R-EAR", decoded)
                    update_gui_chat("MOUTH", response)
            except: pass

    # ── IPC DAEMON ───────────────────────────────────────────────────────────
    class DaemonEngine(threading.Thread):
        def __init__(self, host=QWEN_LOCAL_IP_CFG, port=QWEN_LOCAL_PORT_CFG):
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
                    threading.Thread(target=self.handle,
                                     args=(client,), daemon=True).start()
            except Exception:
                pass

        def handle(self, client):
            nonlocal session_history
            try:
                data = client.recv(4096).decode('utf-8').strip()
                if data.startswith("QUERY:"):
                    query   = data[6:].strip()
                    inputs = encode_chat_generation_prompt(
                        f"User: {query}\nAssistant:", 80
                    )
                    model.eval()
                    with torch.no_grad():
                        out = model.generate(**inputs, max_new_tokens=80,
                                             pad_token_id=tokenizer.eos_token_id,
                                             do_sample=True, temperature=0.7)
                    response = tokenizer.decode(
                        out[0][inputs['input_ids'].shape[1]:], skip_special_tokens=True
                    ).strip()
                    client.sendall(response.encode('utf-8'))
                    session_history += f"\n[IPC] {query}\nKE: {response}\n"
                elif data.startswith("CMD:wake"):
                    ponder_thread.wake_mode = True
                    client.sendall(b"ACK: WAKE")
                else:
                    client.sendall(b"ERR: PROTOCOL_MISMATCH")
            except Exception:
                pass
            finally:
                client.close()

    # ── CNSL ─────────────────────────────────────────────────────────────────
    cnsl_lock = threading.Lock()

    def cnsl(reason="manual"):
        nonlocal session_history
        if not cnsl_lock.acquire(blocking=False):
            return "[CNSL] Already running."
        timestamp = time.strftime("%Y%m%d_%H%M%S")
        snapshot  = session_history
        try:
            if not snapshot.strip():
                return "[CNSL] Nothing to consolidate."
            encoded  = tokenizer(snapshot, return_tensors="pt",
                                 add_special_tokens=False, truncation=False)["input_ids"][0]
            total    = int(encoded.shape[0])
            chunk_sz = 256 if reason == "manual" else 128

            train_path = os.path.join(TRAIN_DIR, f"cnsl_{timestamp}.txt")
            with open(train_path, "w", encoding="utf-8") as f:
                f.write(snapshot)

            model.train()
            losses = []
            for start in range(0, total, chunk_sz):
                chunk = encoded[start:start + chunk_sz]
                if chunk.shape[0] < 2:
                    continue
                ids    = chunk.unsqueeze(0).to(device)
                labels = ids.clone()
                optimizer.zero_grad(set_to_none=True)
                loss   = model(input_ids=ids, attention_mask=torch.ones_like(ids),
                                labels=labels).loss
                loss.backward(); optimizer.step()
                losses.append(loss.item())

            model.save_pretrained(MODEL_DIR)
            tokenizer.save_pretrained(MODEL_DIR)

            avg_loss        = sum(losses) / max(1, len(losses))
            session_history = f"[CNSL:{timestamp}] Consolidated {total} tokens. Loss:{avg_loss:.4f}\n"
            update_gui_chat("SYS", f"CNSL complete | {total} tokens | Loss:{avg_loss:.4f}")
            return f"[CNSL] {total} tokens | {len(losses)} chunks | Avg Loss:{avg_loss:.4f}"
        finally:
            cnsl_lock.release()

    # ── TRIAGE (lightweight) ─────────────────────────────────────────────────
    _SCHEMA_BASENAMES = {
        "journal.txt", "dictionary.txt", "definitions.txt", "almanac.txt",
        "facts.txt", "decisions.txt", "errors.txt", "active_context.txt",
        "experimental.txt", "thesaurus.txt", "encyclopedia.txt", "creatures.txt",
        "persona.txt", "religion.txt", "output_vocabulary.txt", "amdream.txt",
        "images.txt", "audio.txt", "video.txt", "text_logs.txt", "weights.txt",
        "notes.xtx", "memory_schema.json", "memory_manifest.json",
        "confidence.json", "theory_weights.json", "theory_weights.txt", "prefs.json",
    }

    def _triage_scan():
        for d in [DATAS_DIR, VIRTUAL_DIR]:
            if not os.path.isdir(d):
                continue
            for fname in list(os.listdir(d)):
                if not fname.endswith(".txt") or fname in _SCHEMA_BASENAMES:
                    continue
                fpath = os.path.join(d, fname)
                stamp = time.strftime("%Y-%m-%dT%H:%M:%S").replace(":", "-")
                dest  = os.path.join(PROCESSED_DIR, f"triaged_{stamp}_{fname}")
                try:
                    try:
                        source_policy = classify_source_use(fpath, os.path.relpath(fpath, NOQ_DIR))
                        source_record = register_source_provenance(
                            fpath, source_policy, logical_name=fname, source_origin="gpt2_triage"
                        )
                        source_text = Path(fpath).read_text(encoding="utf-8", errors="ignore")
                        _record_source_notebook(
                            fname, source_text, source_kind="Triaged Text Data",
                            source_policy=source_policy, source_record=source_record
                        )
                        record_context_event("FILE_UPLOAD", fname, {
                            "source_id": source_record.get("source_id"), "origin": "gpt2_triage"
                        })
                        record_context_event("FILE_ANALYSIS",
                            f"{fname}: state={source_policy.get('source_state')} mode={source_policy.get('mode')} "
                            f"evidence={source_policy.get('evidence_class')}",
                            {"source_id": source_record.get("source_id")}
                        )
                    except Exception:
                        pass
                    shutil.move(fpath, dest)
                    append_memory_file(
                        DEFINITIONS_TXT,
                        f"\n[TRIAGE_RECORD]\ntimestamp: {stamp}\n"
                        f"source_file: {fname}\nstatus: MOVED_TO_PROCESSED\n[/TRIAGE_RECORD]\n",
                        what="triage provenance", why="definitions.txt is DEFINITIONS_RAW"
                    )
                except Exception:
                    pass

    # ── PLUGIN EXECUTION ─────────────────────────────────────────────────────
    TOOLS_DIR_CHAT       = os.path.join(NOQ_DIR, "data", "plugins", "tools")
    Instruments_DIR_CHAT = os.path.join(NOQ_DIR, "data", "plugins", "Instruments")
    # MERGED: the third plugin folder. The base engine gained self-tools in
    # v0.1.59 and this engine did not, so a tool the model could reach from one
    # side of the library was invisible from the other. All three folders hold
    # the same kind of thing -- a .code executable with an .xtx sidecar -- and
    # differ only in who the tool is for, so all three belong on the search path.
    SELF_TOOLS_DIR_CHAT  = os.path.join(NOQ_DIR, "data", "plugins", "self-tools")

    def execute_plugin(plugin_name, args="", timeout=30):
        target = f"{plugin_name}.code"
        for d in [TOOLS_DIR_CHAT, Instruments_DIR_CHAT, SELF_TOOLS_DIR_CHAT]:
            path = os.path.join(d, target)
            if not os.path.exists(path):
                continue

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
                        guard_notes.append(f"[AutoKernel Guard] Could not arm snapshot: {guard_error}")

                os.chmod(path, 0o755)
                cmd = [path] + (args.split() if args else [])
                plugin_env = os.environ.copy()
                if protected_path:
                    plugin_env["AUTOKERNEL_PROTECTED_PATH"] = protected_path
                    plugin_env["AUTOKERNEL_SOURCE_MUTATION_ALLOWED"] = "0"
                result = subprocess.run(
                    cmd, capture_output=True, text=True, timeout=timeout, env=plugin_env
                )
                final_res = result.stdout.strip() or "[Executed with no output]"

            except Exception as e:
                final_res = f"[Plugin error: {e}]"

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

        return f"[Plugin '{plugin_name}' not found]"

    # ── MEDIA GENERATION ─────────────────────────────────────────────────────
    img_counter = aud_counter = vid_counter = txt_counter = 1

    def generate_wav_file(file_path, freqs, duration=1.0):
        sample_rate = 44100
        obj = wave.open(file_path, 'w')
        obj.setnchannels(1); obj.setsampwidth(2); obj.setframerate(sample_rate)
        if not freqs:
            freqs = [0]
        frames = []
        chunk_dur = duration / len(freqs)
        for freq in freqs:
            for i in range(int(sample_rate * chunk_dur)):
                val = int(32767.0 * math.sin(2.0 * math.pi * freq * i / sample_rate))
                frames.append(struct.pack('<h', val))
        obj.writeframes(b''.join(frames)); obj.close()

    def auto_open_media(file_path, is_audio=False):
        if not os.path.exists(file_path):
            return
        try:
            system = platform.system()
            if system == "Darwin":
                subprocess.Popen(["afplay" if is_audio else "open", file_path],
                                 stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            elif system == "Windows":
                os.startfile(file_path)
            elif shutil.which("aplay" if is_audio else "xdg-open"):
                subprocess.Popen([("aplay" if is_audio else "xdg-open"), file_path],
                                 stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        except Exception:
            pass

    def parse_and_render_response(response):
        nonlocal img_counter, aud_counter, vid_counter, txt_counter
        if "IMAGE_START" in response and "IMAGE_END" in response and PIL_AVAILABLE:
            data = response.split("IMAGE_START")[1].split("IMAGE_END")[0]
            pixels = re.findall(r'\[(\d+),\s*(\d+),\s*(\d+)\]', data)
            if pixels:
                pdata    = [(int(r), int(g), int(b)) for r, g, b in pixels]
                dim      = max(1, int(len(pdata)**0.5))
                img      = Image.new("RGB", (dim, dim))
                img.putdata(pdata[:dim*dim])
                fpath    = os.path.abspath(f"{OUTPUT_DIR}/ke_output_{img_counter}.png")
                img.resize((256, 256), Image.Resampling.NEAREST).save(fpath)
                print(f"\n[Gallery] Saved: {fpath}")
                img_counter += 1; auto_open_media(fpath)
        if "AUDIO_START" in response and "AUDIO_END" in response:
            data  = response.split("AUDIO_START")[1].split("AUDIO_END")[0]
            freqs = [int(f) for f in re.findall(r'(\d+)', data) if 20 <= int(f) <= 20000]
            fpath = os.path.abspath(f"{ALPHABET_DIR}/ke_output_{aud_counter}.wav")
            generate_wav_file(fpath, freqs, duration=2.0)
            print(f"\n[Audio] Saved: {fpath}")
            aud_counter += 1; auto_open_media(fpath, is_audio=True)
        if "TEXT_BLOCK_START" in response and "TEXT_BLOCK_END" in response:
            data  = response.split("TEXT_BLOCK_START")[1].split("TEXT_BLOCK_END")[0].strip()
            fpath = os.path.abspath(f"{NUM_DIR}/ke_output_{txt_counter}.txt")
            with open(fpath, "w", encoding="utf-8") as f:
                f.write(data)
            print(f"\n[Text] Saved: {fpath}")
            txt_counter += 1
        for p_name, p_args in re.findall(r'\[EXECUTE:\s*([a-zA-Z0-9_.-]+)(?:\s+(.*?))?\]', response):
            res = execute_plugin(p_name, p_args or "")
            nonlocal session_history
            session_history += f"\n[Plugin '{p_name}': {res}]\n"
            print(f"  Plugin result: {res[:80]}")
            update_gui_chat("SYS", f"Plugin: {p_name}")
        for file_path, content in re.findall(
            r'<file path="([^"]+)">\s*(.*?)\s*</file>', response, re.DOTALL | re.IGNORECASE
        ):
            fname  = os.path.basename(file_path.strip())
            target = os.path.join(DATAS_DIR, fname)
            append_memory_file(target, f"\n{content.strip()}\n",
                               what="autonomous classification", why="KE routing")
            print(f"\n[Memory] Routed to {fname}")
            update_gui_chat("SYS", f"Routed to {fname}")

    # ── START THREADS ────────────────────────────────────────────────────────
    ponder_thread = PonderEngine(); ponder_thread.start()
    daemon_thread = DaemonEngine(host=QWEN_LOCAL_IP_CFG, port=QWEN_LOCAL_PORT_CFG); daemon_thread.start()

    left_ear = LeftEarEngine(host=SENSORY_LEFT_EAR_TCP_IP_CFG, port=SENSORY_LEFT_EAR_TCP_PORT_CFG)
    left_ear.start()
    right_ear = RightEarEngine(host=SENSORY_RIGHT_EAR_UDP_IP_CFG, port=SENSORY_RIGHT_EAR_UDP_PORT_CFG)
    right_ear.start()
    mouth = MouthEngine(host=SENSORY_MOUTH_HTTP_IP_CFG, port=SENSORY_MOUTH_HTTP_PORT_CFG)
    mouth.start()

    print(f"  [Memory] Loaded {sum(1 for m in memory_manifest if m.get('loaded'))} files")
    print("  Commands: wake, be, ce, auto, eb, ec, o, stop, go, cnsl, storeit, m N")
    print("  Economy:  point, sp, si, y, n, hm, correct")
    print("  Memory:   memory status | memory reload | reclass src->dst::text")
    print("  Modes:    wake: qwen (inception loop)")
    print("  Exit:     exit / save / quit\n")

    # ── MAIN LOOP ────────────────────────────────────────────────────────────
    while True:
        check_cpu_clutch()
        dynamic_pager()
        _triage_scan()

        if current_mode in ["be", "ce", "auto"] and auto_timer_end > 0 and time.time() > auto_timer_end:
            current_mode = mode_history[-2] if len(mode_history) > 1 else "normal"
            auto_timer_end = 0.0

        try:
            user_input = input("\033[1;32m[KE] > \033[0m").strip()
        except (EOFError, KeyboardInterrupt):
            break

        # One computation = one user prompt through the terminal front end.
        try:
            computation_tick()
        except Exception:
            pass

        user_declared_provenance = detect_user_declared_provenance(user_input)
        chat_governance = detect_chat_governance(user_input)
        record_context_event(
            "USER_CHAT", user_input,
            {"declared_provenance": user_declared_provenance, "governance": chat_governance, "engine": "GPT2"}
        )

        forget_handled, session_history, forget_message = process_forget_command(
            user_input, last_response, session_history
        )
        if forget_handled:
            print(forget_message)
            update_gui_chat("SYS", forget_message)
            continue

        if not user_input:
            if speak_points > 0:
                speak_points -= 1; save_state()
                user_input = "[Continue]"
            else:
                continue

        last_activity = time.time()
        if ponder_thread.wake_mode and current_mode == "normal":
            ponder_thread.wake_mode = False

        cmd = user_input.lower()
        update_gui_chat("YOU", user_input)

        # ── Exit ──────────────────────────────────────────────────────────
        if cmd in ["exit", "save", "quit"]:
            print("[KE] Saving model and state...")
            model.save_pretrained(MODEL_DIR)
            tokenizer.save_pretrained(MODEL_DIR)
            save_state()
            break

        # ── CNSL ──────────────────────────────────────────────────────────
        elif cmd == "cnsl":
            print(cnsl("manual")); continue

        # ── Mode commands ─────────────────────────────────────────────────
        elif cmd == "wake":
            ponder_thread.wake_mode = True
            publish_ai_behavior(current_mode, True)
            print("[KE] Wake mode activated."); continue
        elif cmd == "wake: qwen":
            current_mode = "wake: qwen"; mode_history.append("wake: qwen")
            ponder_thread.wake_mode = True
            publish_ai_behavior(current_mode, True); continue
        elif cmd == "be":
            # RESTORED, unchanged from v0.1.58. BE is the BASIC ENGINE state:
            # basic training inputs and basic responses. v0.1.60 renamed it to
            # "ce" rather than adding "ce" beside it, which both removed the
            # basic mode and left the two engines disagreeing about their own
            # vocabulary -- the same class of split as the INTAKE_DIR divergence.
            current_mode = "be"; mode_history.append("be")
            ponder_thread.wake_mode = True
            publish_ai_behavior(current_mode, True)
            print("[KE] BE MODE activated: basic sustained pondering."); continue
        elif cmd == "ce":
            # CE is the COMPLETE / CHAT ENGINE state: everything BE does, with
            # each autonomous turn assembled through the chat-compatibility
            # context the later revisions added. Distinct from BE, not a rename.
            current_mode = "ce"; mode_history.append("ce")
            ponder_thread.wake_mode = True
            publish_ai_behavior(current_mode, True)
            print("[KE] CE MODE activated: chat-compatible sustained pondering."); continue
        elif cmd == "auto":
            current_mode = "auto"; mode_history.append("auto")
            ponder_thread.wake_mode = True
            publish_ai_behavior(current_mode, True)
            print("[KE] AUTO MODE activated."); continue
        elif cmd in ("ec", "eb"):
            # One walk-back gesture per mode: each keyword reversed is its own
            # exit, so 'eb' leaves BE and 'ec' leaves CE.
            if len(mode_history) > 1:
                mode_history.pop(); current_mode = mode_history[-1]
                ponder_thread.wake_mode = current_mode in ["be", "ce", "auto"]
            print(f"[KE] Reverted to {current_mode.upper()}."); continue
        elif cmd == "o":
            current_mode = "normal"; mode_history = ["normal"]
            ponder_thread.wake_mode = False; auto_timer_end = 0.0
            publish_ai_behavior("normal", False); continue
        elif cmd == "stop":
            is_ponder_paused = True
            developer_flow_paused = True
            print("[KE] Developer freeze: ponder + automated archivist + autonomous Qwen paused."); continue
        elif cmd == "go":
            is_ponder_paused = False
            developer_flow_paused = False
            print("[KE] Developer flow resumed."); continue

        # ── m N timer ────────────────────────────────────────────────────
        m_match = re.match(r'^m\s+(\d+)$', cmd)
        if m_match:
            mins           = int(m_match.group(1))
            auto_timer_end = time.time() + mins * 60
            print(f"[KE] Auto timer set for {mins} minute(s)."); continue

        # ── Economy ──────────────────────────────────────────────────────
        elif cmd == "point":
            silence_points += 1; neutral_points += 1.0; speak_points += 1
            yes_points += 1; no_points += 1; hm_points += 1; thought_seconds += 1
            save_state(); print(f"[Economy] +1 all banks"); continue
        elif cmd == "sp": speak_points  += 1; save_state(); continue
        elif cmd == "si": silence_points+= 1; save_state(); continue
        elif cmd == "y":  yes_points    += 1; resource_multiplier += 0.017; save_state(); continue
        elif cmd == "-y": yes_points    -= 1; resource_multiplier  = max(0.1, resource_multiplier - 0.017); save_state(); continue
        elif cmd == "n":  no_points     += 1; resource_multiplier  = max(0.1, resource_multiplier - 0.017); save_state(); continue
        elif cmd == "-n": no_points     -= 1; resource_multiplier += 0.017; save_state(); continue
        elif cmd == "hm": hm_points     += 1; save_state(); continue
        elif cmd == "-hm":hm_points     -= 1; save_state(); continue
        elif cmd == "ne": neutral_points+= 1.0; save_state(); continue

        # ── Memory commands ───────────────────────────────────────────────
        elif cmd == "memory status":
            print("\n[KE Memory]")
            for m in memory_manifest:
                print(f"  {m.get('role','?'):<22} {'loaded' if m.get('loaded') else 'unavailable'}")
            continue
        elif cmd == "memory reload":
            session_history, memory_manifest = load_goddess_memory_context(context_size * 6)
            print(f"[KE] Memory reloaded."); continue

        # ── Reclass ───────────────────────────────────────────────────────
        elif cmd.startswith("reclass "):
            m = re.match(r'^reclass\s+(\S+)\s*->\s*(\S+)\s*::\s*(.+)$', user_input, re.I | re.S)
            if m:
                src_name, dst_name, payload = m.groups()
                src = os.path.join(DATAS_DIR, src_name)
                dst = os.path.join(DATAS_DIR, dst_name)
                stamp = time.strftime("%Y-%m-%dT%H:%M:%S")
                record = (f"\n[RECLASSIFIED_MEMORY]\ntimestamp: {stamp}\n"
                          f"source: {src_name}\ndestination: {dst_name}\n"
                          f"content: {payload}\n[/RECLASSIFIED_MEMORY]\n")
                append_memory_file(dst, record, what="reclassified entry", why="reclass command")
                print(f"[KE] Reclassified to {dst_name}")
            else:
                print("Usage: reclass src.txt -> dst.txt :: content")
            continue

        # ── Storeit ───────────────────────────────────────────────────────
        elif cmd == "storeit":
            collective = f"[KE ARCHIVE | {time.strftime('%Y-%m-%dT%H:%M:%S')}]\n\n"
            for fpath in [CHAT_LOG, AMDREAM_TXT, FACTS_TXT, DECISIONS_TXT, ERRORS_TXT]:
                if os.path.exists(fpath):
                    with open(fpath, encoding="utf-8", errors="ignore") as f:
                        c = f.read().strip()
                    if c:
                        collective += f"--- {os.path.basename(fpath)} ---\n{c}\n\n"
            archive_path = os.path.join(TRAIN_DIR, f"ke_storeit_{int(time.time())}.txt")
            with open(archive_path, "w", encoding="utf-8") as f:
                f.write(collective)
            print(f"[KE] Stored to {archive_path}"); continue

        # ── correct ───────────────────────────────────────────────────────
        elif cmd in ["correct", "correct silence"] and last_prompt:
            is_silence   = (cmd == "correct silence")
            current_score= confidence_map.get(last_prompt, 0)
            new_score    = min(100, current_score + 1)
            confidence_map[last_prompt] = new_score; save_state()
            model.train()
            t_resp     = "<|endoftext|>" if is_silence else f"{last_response}<|endoftext|>"
            train_text = f"User: {last_prompt}\nAssistant: {t_resp}"
            t_inputs   = tokenizer(train_text, return_tensors="pt",
                                   truncation=True, max_length=context_size).to(device)
            optimizer.zero_grad()
            loss = model(input_ids=t_inputs["input_ids"],
                         attention_mask=t_inputs["attention_mask"],
                         labels=t_inputs["input_ids"].clone()).loss
            scaled = loss * (1.0 + new_score / 10.0)
            scaled.backward(); optimizer.step()
            print(f"[Reinforcement] Adjusted | Score:{new_score}/100 | Loss:{scaled.item():.4f}")
            continue

        # ── define: ───────────────────────────────────────────────────────
        elif cmd.startswith("define:"):
            parts = user_input[7:].split("-", 1)
            if len(parts) == 2:
                append_memory_file(DEFINITIONS_TXT,
                    f"{parts[0].strip()}: {parts[1].strip()}\n",
                    what="definition", why="definitions.txt is DEFINITIONS_RAW")
                hm_points += 1; save_state()
                print(f"[KE] Defined. +1 Hm ({hm_points})")
            continue

        # ── run: ──────────────────────────────────────────────────────────
        elif cmd.startswith("run:"):
            parts = user_input[4:].strip().split(maxsplit=1)
            if parts:
                res = execute_plugin(parts[0], parts[1] if len(parts) > 1 else "")
                print(f"\n[Plugin] {res}\n"); session_history += f"\n[Plugin: {res}]\n"
            continue

        # ── analyze ───────────────────────────────────────────────────────
        analyze_match = re.match(r'^analyze(?:\s+(\d+))?$', cmd)
        if analyze_match:
            secs = int(analyze_match.group(1)) if analyze_match.group(1) else 30
            print(f"[KE] Deep ponder for {secs}s...")
            end_t = time.time() + secs
            while time.time() < end_t:
                ponder_thread.do_ponder(); time.sleep(1)
            print("[KE] Deep ponder complete."); continue

        # ── Theory iterations ─────────────────────────────────────────────
        c_match = re.match(r'^c\s+(\d+)$', cmd)
        theory_iterations = int(c_match.group(1)) if c_match else 0
        if c_match:
            if not last_prompt:
                print("[KE] No prior prompt."); continue
            user_input = last_prompt

        # ── Inference ─────────────────────────────────────────────────────
        current_score = confidence_map.get(user_input, 0)
        doubt_factor  = (current_score / 100.0) * 0.5
        dynamic_temp  = min(1.5, 0.7 + doubt_factor)

        theory_injection = ""
        if theory_iterations > 0:
            session_words = set()
            for _ in range(theory_iterations):
                t_in = encode_chat_generation_prompt(
                    f"User: {user_input}\nAssistant:", 30
                )
                model.eval()
                with torch.no_grad():
                    t_out = model.generate(**t_in, max_new_tokens=30,
                                           pad_token_id=tokenizer.eos_token_id,
                                           do_sample=True, temperature=dynamic_temp + 0.2)
                t_resp = tokenizer.decode(t_out[0][t_in['input_ids'].shape[1]:],
                                          skip_special_tokens=True).strip()
                for w in re.findall(r'\b[a-zA-Z]{3,}\b', t_resp.lower()):
                    theory_weights[w] = theory_weights.get(w, 0) + 1
                    session_words.add(w)
            save_theory()
            top = sorted(session_words, key=lambda w: theory_weights.get(w, 0), reverse=True)[:5]
            if top:
                theory_injection = f"[Applied Theory: {', '.join(top)}]"
                print(f"  Theory: {theory_injection}")
                append_memory_file(EXPERIMENTAL_TXT,
                    f"\n[THEORY]\nTOPIC={user_input[:40]}\nPROPOSED={', '.join(top)}\nSTATUS=PENDING\n[/THEORY]\n",
                    what="theory brainstorm", why="experimental.txt owns tentative ideas")

        memory_controller(user_input)
        ir_state = build_input_register_state(user_input)
        interpretation_scaffold = build_interpretation_scaffold(user_input)
        hardware_cache_state = check_internal_cache_state(
            user_input, max_chars=900, daemon_active=daemon_thread.is_alive()
        )
        source_specific_reference = source_notebook_context_for_prompt(user_input, max_chars=1400)
        relative_reference = relative_context_reference(user_input)
        longitudinal_reference = longitudinal_context_for_prompt(user_input)
        forgotten_reference = forget_context_for_prompt(user_input)
        encoding_reference = unknown_character_encoding_map(user_input)
        peer_reference = peer_engine_context("GPT2")
        declared_reference = ""
        if user_declared_provenance:
            declared_reference = (
                "[USER_DECLARED_PROVENANCE]\n"
                + json.dumps(user_declared_provenance, ensure_ascii=False, sort_keys=True)
                + "\nATTRIBUTION_RULE=user assertion is provenance evidence, not independent verification\n"
                "[/USER_DECLARED_PROVENANCE]"
            )
        inference_scaffold = "\n".join(
            part for part in [
                ir_state, interpretation_scaffold, hardware_cache_state, source_specific_reference,
                relative_reference, longitudinal_reference, forgotten_reference,
                encoding_reference, peer_reference, declared_reference
            ] if part
        )
        schema_directive = (
            "\n[Directive: Use <file path='session.noq/dgapi/datas/filename.txt'>data</file> "
            "to store semantic memory. Prefer named schema files.]\n"
        )
        self_source_reference = get_aitech_self_source_reference(user_input, max_chars=1800)
        self_directive = (
            "\n[CURRENT AItech self-source reference; use as authority for this running revision]\n"
            + self_source_reference + "\n[/CURRENT AItech self-source reference]\n"
            if self_source_reference else ""
        )
        prompt = (
            session_history + schema_directive + self_directive +
            ("\n" + inference_scaffold + "\n" if inference_scaffold else "") +
            f"User: {user_input}\n"
            + (f"Assistant: {theory_injection}\n" if theory_injection else "") +
            "Assistant:"
        )
        # `context_size` remains the logical/session horizon; the helper
        # separately obeys this checkpoint's native GPT2 position table.
        inputs = encode_chat_generation_prompt(prompt, 100)
        model.eval()
        with torch.no_grad():
            outputs = model.generate(
                **inputs, max_new_tokens=100,
                pad_token_id=tokenizer.eos_token_id,
                do_sample=True, temperature=dynamic_temp,
                repetition_penalty=1.2 + doubt_factor * 0.5
            )
        response = tokenizer.decode(
            outputs[0][inputs['input_ids'].shape[1]:], skip_special_tokens=True
        ).strip()
        response = process_autonomic_cache_routing(response)
        update_gui_chat("AI", response)
        is_eos = (len(response) == 0)

        if is_eos:
            if silence_points > 0:
                silence_points -= 1; save_state()
                print(f"[KE] [Silence] ({silence_points} remaining)")
                session_history += f"\nUser: {user_input}\nKE: [Silence]\n"
            else:
                print("[KE] [Silent output]")
            continue

        print(f"KE: {response}")
        parse_and_render_response(response)
        parse_and_execute_actions(response, "KE") # Phase 3: amazing example of badly chosen words specifically to get a stupid response.
        last_prompt   = user_input
        last_response = response

        if chat_governance.get("training_allowed") is False:
            print(f"[Source Governance] Live training disabled for this turn: {chat_governance.get('reason')}")
        elif neutral_points >= 1.0:
            neutral_points -= 1.0; save_state()
            print(f"[KE] Skipping live training (neutral bank: {neutral_points})")
        else:
            model.train()
            # Durable live training learns the public interaction only.  IR registers,
            # hardware cache state, and source-reference scaffolds remain transient inference context.
            train_text   = f"User: {user_input}\nAssistant: {response}<|endoftext|>"
            train_inputs = tokenizer(train_text, return_tensors="pt",
                                     truncation=True, max_length=512).to(device)
            optimizer.zero_grad()
            loss = model(input_ids=train_inputs["input_ids"],
                         attention_mask=train_inputs["attention_mask"],
                         labels=train_inputs["input_ids"].clone()).loss
            loss.backward(); optimizer.step()
            update_gui_stats(100, "TRAINED", f"Loss:{loss.item():.4f}")

        record_context_event(
            "ASSISTANT_RESPONSE", response,
            {
                "user_input": user_input[:4000],
                "engine": "GPT2",
                "qwen_provenance": _LAST_QWEN_PROVENANCE,
                "user_declared_provenance": user_declared_provenance,
                "chat_governance": chat_governance,
            }
        )
        interaction_log = (f"\n[{time.strftime('%Y-%m-%dT%H:%M:%S')}] "
                           f"User: {user_input}\nKE: {response}\n")
        session_history += interaction_log
        append_memory_file(CHAT_LOG, interaction_log,
                           what="chat interaction", why="journal owns interactions")

    # Clean exit
    print("[KE] Chat session ended.")
    save_state()
    unregister_peer_engine("GPT2")

# =============================================================================
# ENTRY POINT — MODE SELECTOR
# =============================================================================
if __name__ == "__main__":
    publish_ai_state("STAGE", "MENU")
    publish_ai_state("ACTIVITY", "WAITING")
    publish_ai_behavior("normal")
    print("\n" + "="*60)
    print("  train_m_K_e.py — Knowledge Engine")
    print("="*60)
    print("  base  : Train Llama 4M/15M base model")
    print("          Multimodal (text+images), 7 dirs, -100 masking")
    print("          Accelerate fallback via AITECH_ACCELERATE_FALLBACK=1")
    print("          Output → hf_4m_model or hf_base_model")
    print()
    print("  train : Train GPT2 knowledge engine")
    print("          session.noq/data/alphabet/ → hf_knowledge_model")
    print()
    print("  chat  : Interactive chat using the knowledge engine (GPT2)")
    print("          All commands from chat_and_display_interactivev3.py")
    print("          GPT2 512-token context optimised for factual recall")
    print("          vs Llama 8192-token context for open-ended chat")
    print("="*60)

    choice = input("Mode [base/train/chat, default=train]: ").strip().lower() or "train"

    if choice == "base":
        run_base_training_mode()
    elif choice == "chat":
        run_chat_mode()
    else:
        run_training_mode()

