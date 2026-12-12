#!/usr/bin/env python3
"""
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
"""

"""
Interactive_knowledge_shell.py — Goddess Matrix Model Conversion Conduit
=========================================================================

Acts as the bridge between the training world (HuggingFace checkpoints)
and the inference world (production GGUF for KoboldCpp / llama.cpp).

DECOMPRESS  GGUF → HuggingFace
  Shows every GGUF file visible to orchestrator_core.py (active GGUF,
  AIDev/models/, session.noq/models/*.gguf).  User selects one; the shell
  extracts tensors and metadata via the gguf Python package and writes a
  train-ready HuggingFace checkpoint into session.noq/models/.

BUILD       HuggingFace → GGUF
  Shows every HF checkpoint visible to train_m_K_e.py and
  chat_and_display_interactivev3.py (any session.noq/models/<dir>/config.json).
  User selects one and a quantisation type; the shell converts with
  llama.cpp's convert_hf_to_gguf.py when available, or the gguf package
  directly for GPT2 models.
"""

import os, sys, json, time, shutil, struct, subprocess, re
from pathlib import Path

# ── OPTIONAL IMPORTS ──────────────────────────────────────────────────────────
try:
    import torch
    TORCH_AVAILABLE = True
except ImportError:
    TORCH_AVAILABLE = False

try:
    import gguf                    # pip install gguf
    GGUF_AVAILABLE = True
except ImportError:
    GGUF_AVAILABLE = False

try:
    from transformers import (
        AutoConfig, AutoModelForCausalLM, AutoTokenizer,
        GPT2Config, GPT2LMHeadModel, GPT2Tokenizer,
        LlamaConfig, LlamaForCausalLM,
    )
    HF_AVAILABLE = True
except ImportError:
    HF_AVAILABLE = False

try:
    import safetensors.torch as st
    ST_AVAILABLE = True
except ImportError:
    ST_AVAILABLE = False

# ── PATHS ─────────────────────────────────────────────────────────────────────
BASE_DIR   = Path(os.getcwd())
NOQ_DIR    = Path(os.environ.get("AITECH_NOQ_DIR",
                                  str(BASE_DIR / "session.noq")))
AITECH_ROOT = Path(os.environ.get("AITECH_ROOT",
                                   str(BASE_DIR)))

# Orchestrator's search roots (mirrors orchestrator_core.py path taxonomy)
AIDEV_ROOT     = Path(os.environ.get("AIDEV_ROOT",
                                      str(AITECH_ROOT / "AIDev")))
AIDEV_MODELS   = AIDEV_ROOT / "models"
NOQ_MODELS     = NOQ_DIR    / "models"
ACTIVE_GGUF    = Path(os.environ.get("AITECH_ACTIVE_GGUF", "")).resolve() \
                 if os.environ.get("AITECH_ACTIVE_GGUF") else None

# Display protocol
ASCIIART = str(NOQ_DIR / "asciiart.txt")
TEXTART  = str(NOQ_DIR / "textart.txt")
CHATART  = str(NOQ_DIR / "chatart.txt")

# Engine ownership map (which HF dir belongs to which script)
HF_OWNERS = {
    "hf_knowledge_model": ["train_m_K_e.py", "train_m_K_e (chat mode)"],
    "hf_4m_model":        ["chat_and_display_interactivev3.py (4M Llama)"],
    "hf_base_model":      ["chat_and_display_interactivev3.py (15M Llama)"],
}

# Known llama.cpp converter locations (searched in order)
LLAMA_CPP_CONVERTERS = [
    "convert_hf_to_gguf.py",
    "../llama.cpp/convert_hf_to_gguf.py",
    "../../llama.cpp/convert_hf_to_gguf.py",
    str(Path.home() / "llama.cpp" / "convert_hf_to_gguf.py"),
    "/usr/local/lib/llama.cpp/convert_hf_to_gguf.py",
]

QUANT_TYPES = ["f16", "q8_0", "q4_0", "q4_k_m", "q5_k_m", "q6_k"]

# ── DISPLAY PROTOCOL HELPERS ──────────────────────────────────────────────────
def _write_art(*lines):
    try:
        NOQ_DIR.mkdir(parents=True, exist_ok=True)
        with open(ASCIIART, "w", encoding="utf-8") as f:
            f.write("\n".join(str(l) for l in lines) + "\n")
    except OSError:
        pass

def _write_text_view(name, title, *lines):
    try:
        with open(TEXTART, "w", encoding="utf-8") as f:
            f.write(f"[VIEW:{name}] {title}\n")
            for l in lines:
                f.write(str(l) + "\n")
            f.write("[/VIEW]\n")
    except OSError:
        pass

def _write_progress(pct, label=""):
    try:
        with open(TEXTART, "a", encoding="utf-8") as f:
            f.write(f"[PROGRESS:{pct}] {label}\n")
    except OSError:
        pass

def _write_chat(role, text):
    try:
        safe = str(text).replace("\n", " ")[:300]
        with open(CHATART, "a", encoding="utf-8") as f:
            f.write(f"[{role}] {safe}\n")
    except OSError:
        pass

# ── TERMINAL HELPERS ──────────────────────────────────────────────────────────
W = shutil.get_terminal_size((80, 24)).columns

def _hr(char="─"):
    print(char * W)

def _banner():
    os.system("clear" if os.name != "nt" else "cls")
    print("\033[1;36m" + "═" * W)
    title = "  ⚡  GODDESS MATRIX — Model Conversion Conduit"
    print(title.center(W))
    print("  HuggingFace  ↔  GGUF  |  Train-Ready  ↔  Production")
    print("═" * W + "\033[0m")

def _ok(msg):   print(f"  \033[0;32m✓\033[0m  {msg}")
def _warn(msg): print(f"  \033[1;33m!\033[0m  {msg}")
def _err(msg):  print(f"  \033[0;31m✗\033[0m  {msg}")
def _info(msg): print(f"  \033[0;36m·\033[0m  {msg}")

def _fmt_size(path):
    """Return human-readable size of a file or directory."""
    p = Path(path)
    if p.is_file():
        b = p.stat().st_size
    elif p.is_dir():
        b = sum(f.stat().st_size for f in p.rglob("*") if f.is_file())
    else:
        return "?"
    for unit in ["B", "KB", "MB", "GB"]:
        if b < 1024:
            return f"{b:.1f} {unit}"
        b /= 1024
    return f"{b:.1f} TB"

def _fmt_mtime(path):
    try:
        return time.strftime("%Y-%m-%d %H:%M",
                             time.localtime(Path(path).stat().st_mtime))
    except Exception:
        return "?"

# ── DEPENDENCY CHECK ──────────────────────────────────────────────────────────
def _check_deps():
    print("\n  \033[1mDependency status:\033[0m")
    deps = [
        ("torch",          TORCH_AVAILABLE,   "pip install torch"),
        ("transformers",   HF_AVAILABLE,      "pip install transformers"),
        ("gguf",           GGUF_AVAILABLE,    "pip install gguf"),
        ("safetensors",    ST_AVAILABLE,      "pip install safetensors"),
    ]
    llama_conv = _find_llama_converter()
    deps.append(("llama.cpp converter", bool(llama_conv), "clone llama.cpp"))
    for name, ok, hint in deps:
        sym = "\033[0;32m✓\033[0m" if ok else "\033[0;31m✗\033[0m"
        hint_str = "" if ok else f"  \033[2m({hint})\033[0m"
        print(f"    {sym}  {name:<22}{hint_str}")
    if llama_conv:
        _info(f"llama.cpp converter: {llama_conv}")

def _find_llama_converter():
    for candidate in LLAMA_CPP_CONVERTERS:
        if os.path.isfile(candidate):
            return candidate
    return None

# ── INVENTORY: what each engine sees ─────────────────────────────────────────
def scan_gguf_models():
    """
    Return list of GGUF files visible to orchestrator_core.py.
    Orchestrator searches: active GGUF env, AIDev/models/, session.noq/models/.
    """
    found = {}
    # Active GGUF set by AItech.sh
    if ACTIVE_GGUF and ACTIVE_GGUF.exists():
        found[str(ACTIVE_GGUF)] = "ACTIVE (env)"
    # AIDev/models/
    for root in [AIDEV_MODELS, NOQ_MODELS]:
        root = Path(root)
        if root.is_dir():
            for p in sorted(root.rglob("*.gguf")):
                key = str(p)
                if key not in found:
                    tag = "(Active)" if "(Active)" in p.name else ""
                    found[key] = f"{root.name}/{tag}" if tag else root.name
    return found   # {path_str: source_label}

def scan_hf_models():
    """
    Return list of HF checkpoints visible to train_m_K_e.py and
    chat_and_display_interactivev3.py — any session.noq/models/<dir>
    that contains config.json.
    """
    found = {}
    if not NOQ_MODELS.is_dir():
        return found
    for d in sorted(NOQ_MODELS.iterdir()):
        if d.is_dir() and (d / "config.json").exists():
            owners = HF_OWNERS.get(d.name, ["Unknown engine"])
            found[str(d)] = owners
    return found   # {path_str: [owner_list]}

def _read_gguf_meta(gguf_path):
    """
    Extract architecture and quantisation type from a GGUF file header
    without loading the full model. Returns a dict of metadata.
    """
    meta = {"arch": "unknown", "quant": "unknown", "params": "?", "context": "?"}
    if not GGUF_AVAILABLE:
        return meta
    try:
        reader = gguf.GGUFReader(gguf_path)
        for field in reader.fields.values():
            k = field.name
            if "architecture" in k:
                meta["arch"] = str(bytes(field.parts[-1]).decode("utf-8", errors="ignore")).strip("\x00")
            elif "file_type" in k:
                ft = int.from_bytes(bytes(field.parts[-1]), "little")
                meta["quant"] = {1:"f16", 2:"q4_0", 7:"q8_0", 15:"q4_k_m",
                                  17:"q5_k_m", 18:"q6_k"}.get(ft, f"type{ft}")
            elif "context_length" in k or "n_ctx_train" in k:
                meta["context"] = str(int.from_bytes(bytes(field.parts[-1]), "little"))
            elif "parameter_count" in k:
                raw = int.from_bytes(bytes(field.parts[-1]), "little")
                if raw > 1_000_000:
                    meta["params"] = f"{raw/1_000_000:.1f}M"
    except Exception:
        pass
    return meta

def _read_hf_meta(hf_dir):
    """Read architecture and parameter count from a HF config.json."""
    meta = {"arch": "unknown", "params": "?", "context": "?"}
    cfg_path = Path(hf_dir) / "config.json"
    try:
        with open(cfg_path, encoding="utf-8") as f:
            cfg = json.load(f)
        meta["arch"] = cfg.get("architectures", ["unknown"])[0] \
                          if "architectures" in cfg else cfg.get("model_type", "unknown")
        # Rough param count from config dimensions
        h  = cfg.get("hidden_size", cfg.get("n_embd", 0))
        L  = cfg.get("num_hidden_layers", cfg.get("n_layer", 0))
        V  = cfg.get("vocab_size", 0)
        if h and L:
            approx = (12 * h * h * L + V * h) / 1_000_000
            meta["params"] = f"~{approx:.0f}M"
        meta["context"] = str(cfg.get("max_position_embeddings",
                               cfg.get("n_positions", "?")))
    except Exception:
        pass
    return meta

# ── DISPLAY: FULL STATUS ─────────────────────────────────────────────────────
def show_status():
    _banner()
    print("\n\033[1;33m  ORCHESTRATOR MODELS (GGUF — production inference)\033[0m")
    _hr()
    ggufs = scan_gguf_models()
    if ggufs:
        for i, (path, label) in enumerate(ggufs.items(), 1):
            meta = _read_gguf_meta(path)
            size = _fmt_size(path)
            mt   = _fmt_mtime(path)
            print(f"  \033[1m{i:2d}.\033[0m  {Path(path).name}")
            print(f"        arch:{meta['arch']:<14} quant:{meta['quant']:<8} "
                  f"ctx:{meta['context']:<8} size:{size:<8} mod:{mt}")
            print(f"        source: {label}")
            print()
    else:
        _warn("No GGUF files found in AIDev/models/ or session.noq/models/")

    print("\n\033[1;33m  TRAINING MODELS (HuggingFace — train-ready checkpoints)\033[0m")
    _hr()
    hfs = scan_hf_models()
    if hfs:
        for i, (path, owners) in enumerate(hfs.items(), 1):
            meta = _read_hf_meta(path)
            size = _fmt_size(path)
            mt   = _fmt_mtime(path)
            print(f"  \033[1m{i:2d}.\033[0m  {Path(path).name}")
            print(f"        arch:{meta['arch']:<20} params:{meta['params']:<8} "
                  f"ctx:{meta['context']:<8} size:{size:<8} mod:{mt}")
            print(f"        owned by: {', '.join(owners)}")
            print()
    else:
        _warn("No HuggingFace checkpoints found in session.noq/models/")

    _write_text_view("status", "MODEL INVENTORY",
                     f"GGUFs (orchestrator): {len(ggufs)}",
                     f"HF checkpoints (train/chat): {len(hfs)}")
    _write_art("MODEL INVENTORY", f"GGUFs: {len(ggufs)}", f"HF: {len(hfs)}")
    input("\n  [Enter] return to menu  ")

# ── BUILD: HuggingFace → GGUF ────────────────────────────────────────────────
def _build_llama_with_llamacpp(hf_dir, out_path, quant):
    """
    Convert a Llama HF checkpoint to GGUF using llama.cpp's converter.
    Runs as a subprocess so stdout streams live to the terminal.
    """
    converter = _find_llama_converter()
    if not converter:
        _err("llama.cpp converter not found. Clone llama.cpp and place "
             "convert_hf_to_gguf.py in the search path.")
        return False
    cmd = [sys.executable, converter, str(hf_dir),
           "--outtype", quant,
           "--outfile", str(out_path)]
    _info(f"Running: {' '.join(cmd)}")
    try:
        result = subprocess.run(cmd, check=True)
        return result.returncode == 0
    except subprocess.CalledProcessError as e:
        _err(f"Converter exited with code {e.returncode}")
        return False
    except FileNotFoundError:
        _err("python3 / converter not found")
        return False

def _build_gpt2_to_gguf(hf_dir, out_path):
    """
    Write a GPT2 HuggingFace checkpoint directly into GGUF format using
    the gguf Python package.  llama.cpp does not support GPT2 natively,
    so this path uses gguf.GGUFWriter to emit tensors in F16 precision.

    The resulting GGUF is loadable by gguf-compatible runtimes that
    support the gpt2 architecture key.
    """
    if not (GGUF_AVAILABLE and TORCH_AVAILABLE and HF_AVAILABLE):
        _err("Requires: gguf, torch, transformers. "
             "pip install gguf torch transformers")
        return False

    _info("Loading GPT2 checkpoint …")
    tok   = GPT2Tokenizer.from_pretrained(str(hf_dir))
    model = GPT2LMHeadModel.from_pretrained(str(hf_dir))
    cfg   = model.config

    writer = gguf.GGUFWriter(str(out_path), arch="gpt2")

    # ── Metadata ──────────────────────────────────────────────────────────
    writer.add_name(Path(hf_dir).name)
    writer.add_file_type(gguf.LlamaFileType.MOSTLY_F16)

    if allow_extraction:
        writer.add_description(f"GPT2 knowledge engine — {Path(hf_dir).name}")
        writer.add_string("aitech.extraction_permitted", "true")
    else:
        writer.add_description(f"GPT2 knowledge engine — {Path(hf_dir).name}. Please do not extract; intended for as-is inference.")
        writer.add_string("aitech.extraction_permitted", "false")
    writer.add_name(Path(hf_dir).name)
    writer.add_uint32("gpt2.context_length",      cfg.n_positions)
    writer.add_uint32("gpt2.embedding_length",     cfg.n_embd)
    writer.add_uint32("gpt2.feed_forward_length",  cfg.n_inner or cfg.n_embd * 4)
    writer.add_uint32("gpt2.block_count",          cfg.n_layer)
    writer.add_uint32("gpt2.attention.head_count", cfg.n_head)
    writer.add_float32("gpt2.attention.layer_norm_epsilon",
                       cfg.layer_norm_epsilon if hasattr(cfg, "layer_norm_epsilon") else 1e-5)
    writer.add_uint32("tokenizer.ggml.model", 0)

    # Vocab
    tokens = [tok.convert_tokens_to_string([tok.convert_ids_to_tokens(i)])
              for i in range(cfg.vocab_size)]
    writer.add_token_list(tokens)
    writer.add_uint32("tokenizer.ggml.bos_token_id",
                      tok.bos_token_id or 0)
    writer.add_uint32("tokenizer.ggml.eos_token_id",
                      tok.eos_token_id or 0)

    writer.write_header_to_file()
    writer.write_kv_data_to_file()

    # ── Tensors ───────────────────────────────────────────────────────────
    _info("Writing tensors (F16) …")
    sd   = model.state_dict()
    total = len(sd)
    for i, (name, tensor) in enumerate(sd.items()):
        t16 = tensor.to(torch.float16).numpy()
        writer.write_tensor_to_file(
            gguf.GGUFTensor(name=name, data=t16)
        )
        _write_progress(int((i + 1) / total * 90), f"tensor {i+1}/{total}")
        if (i + 1) % 20 == 0:
            sys.stdout.write(f"\r    {i+1}/{total} tensors …")
            sys.stdout.flush()

    writer.write_tensors_to_file()
    writer.close()
    sys.stdout.write("\n")
    return True

def run_build():
    _banner()
    print("\n\033[1;33m  BUILD — HuggingFace → GGUF (production)\033[0m")
    _hr()
    hfs = scan_hf_models()
    if not hfs:
        _err("No HuggingFace checkpoints found in session.noq/models/")
        input("  [Enter] return  ")
        return

    items = list(hfs.items())
    for i, (path, owners) in enumerate(items, 1):
        meta = _read_hf_meta(path)
        size = _fmt_size(path)
        print(f"  \033[1m{i:2d}.\033[0m  {Path(path).name:<28}  "
              f"\033[0;36m{meta['arch']:<22}\033[0m  "
              f"{meta['params']:<8}  {size}")
        print(f"        engines: {', '.join(owners)}")
    print(f"  \033[2m 0.   Back\033[0m")

    try:
        choice = int(input("\n  Select model [0 to cancel]: ").strip())
    except ValueError:
        return
    if choice == 0 or choice > len(items):
        return

    hf_dir, owners = items[choice - 1]
    hf_path = Path(hf_dir)
    meta = _read_hf_meta(hf_dir)
    arch = meta["arch"].lower()

    print(f"\n  Selected: \033[1m{hf_path.name}\033[0m  ({meta['arch']}, {meta['params']})")

    # Quant type
    print("\n  Quantisation type:")
    for i, q in enumerate(QUANT_TYPES, 1):
        note = {
            "f16":   "full precision — largest, best quality",
            "q8_0":  "8-bit — near-lossless, large",
            "q4_0":  "4-bit — fast, small, some quality loss",
            "q4_k_m":"4-bit K-means — best 4-bit quality",
            "q5_k_m":"5-bit K-means — balance of size and quality",
            "q6_k":  "6-bit K-means — near q8 quality, smaller",
        }.get(q, "")
        print(f"    {i}.  {q:<12} {note}")
    print("    0.  Back")

    try:
        qchoice = int(input("\n  Select quantisation [default=1 f16]: ").strip() or "1")
    except ValueError:
        qchoice = 1
    if qchoice == 0:
        return
    quant = QUANT_TYPES[min(qchoice - 1, len(QUANT_TYPES) - 1)]

    # --- PROVENANCE TAGGING ---
    try:
        extract_opt = input("\n  Allow future users to extract/unpack this GGUF? [Y/n]: ").strip().lower()
    except (EOFError, KeyboardInterrupt):
        extract_opt = "y"
    allow_extraction = extract_opt not in ("n", "no")

    # Output path
    out_name    = f"{hf_path.name}_{quant}.gguf"
    default_out = str(NOQ_MODELS / out_name)
    out_input   = input(f"\n  Output path [{default_out}]: ").strip()
    out_path    = Path(out_input) if out_input else Path(default_out)
    out_path.parent.mkdir(parents=True, exist_ok=True)

    print(f"\n  \033[1;33mBuilding {hf_path.name} → {out_path.name} …\033[0m")
    _write_art("BUILDING GGUF", hf_path.name, f"quant: {quant}", "0%")
    _write_chat("SYS", f"build: {hf_path.name} -> {out_path.name} [{quant}]")

    success = False
    is_gpt2 = ("gpt2" in arch or "gpt2" in hf_path.name.lower())

    if is_gpt2:
        _info("GPT2 architecture — using direct gguf package writer")
        success = _build_gpt2_to_gguf(hf_dir, out_path, allow_extraction)
    else:
        _info("Llama/non-GPT2 architecture — using llama.cpp converter")
        success = _build_llama_with_llamacpp(hf_dir, out_path, quant)

    if success:
        size = _fmt_size(out_path)
        _ok(f"GGUF written: {out_path}  ({size})")
        _write_progress(100, f"GGUF saved: {out_name}")
        _write_art("BUILD COMPLETE", out_path.name, size, "100%")
        _write_chat("SYS", f"GGUF saved: {out_path}")

        rename = input(
            "\n  Mark as active? Renames to include '(Active)' "
            "[y/N]: "
        ).strip().lower()
        if rename == "y":
            stem = out_path.stem
            active_name = out_path.parent / f"{stem}(Active).gguf"
            # Remove previous active tag from siblings
            for sibling in out_path.parent.glob("*(Active)*.gguf"):
                new_sib = sibling.parent / sibling.name.replace("(Active)", "")
                sibling.rename(new_sib)
                _info(f"Cleared active tag: {sibling.name}")
            out_path.rename(active_name)
            _ok(f"Marked as active: {active_name.name}")
    else:
        _err("Build failed. Check output above for details.")

    input("\n  [Enter] return to menu  ")

# ── DECOMPRESS: GGUF → HuggingFace ───────────────────────────────────────────
def _decompress_gguf_to_hf(gguf_path, out_dir):
    """
    Extract tensors and metadata from a GGUF file and write a
    HuggingFace-compatible checkpoint.

    Supports:
      llama / llama2 / llama3 → LlamaForCausalLM
      gpt2                     → GPT2LMHeadModel
      other                    → AutoModelForCausalLM (best-effort)

    The resulting directory contains config.json + pytorch_model.bin /
    model.safetensors so it can be loaded with from_pretrained() and
    immediately passed to build_and_train_knowledge_engine() or
    run_native_training() in train_m_K_e.py.
    """
    if not (GGUF_AVAILABLE and TORCH_AVAILABLE and HF_AVAILABLE):
        _err("Requires: gguf, torch, transformers.  "
             "pip install gguf torch transformers")
        return False

    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)

    _info(f"Opening GGUF: {gguf_path}")
    try:
        reader = gguf.GGUFReader(str(gguf_path))
    except Exception as e:
        _err(f"Failed to open GGUF: {e}")
        return False

    # ── Read metadata ────────────────────────────────────────────────────
    kv = {}
    for field in reader.fields.values():
        try:
            raw = bytes(field.parts[-1])
            # Try int, then float, then string
            if field.types and field.types[0] in (
                gguf.GGUFValueType.UINT8,  gguf.GGUFValueType.INT8,
                gguf.GGUFValueType.UINT16, gguf.GGUFValueType.INT16,
                gguf.GGUFValueType.UINT32, gguf.GGUFValueType.INT32,
                gguf.GGUFValueType.UINT64, gguf.GGUFValueType.INT64,
            ):
                kv[field.name] = int.from_bytes(raw, "little")
            elif field.types and field.types[0] == gguf.GGUFValueType.FLOAT32:
                kv[field.name] = struct.unpack("<f", raw[:4])[0]
            else:
                kv[field.name] = raw.decode("utf-8", errors="ignore").rstrip("\x00")
        except Exception:
            pass

    arch = str(kv.get("general.architecture", "llama")).lower()
    _info(f"Architecture: {arch}")

    # ── Build config.json ────────────────────────────────────────────────
    def _kv(key, default=None):
        for suffix in [f".{key}", key]:
            for prefix in [arch, ""]:
                candidate = f"{prefix}{suffix}" if prefix else key
                if candidate in kv:
                    return kv[candidate]
        return default

    if "gpt2" in arch:
        cfg_dict = {
            "model_type":       "gpt2",
            "architectures":    ["GPT2LMHeadModel"],
            "n_embd":           _kv("embedding_length", 288),
            "n_layer":          _kv("block_count", 6),
            "n_head":           _kv("attention.head_count", 6),
            "n_positions":      _kv("context_length", 512),
            "n_inner":          _kv("feed_forward_length", None),
            "vocab_size":       _kv("vocab_size", 50257),
            "layer_norm_epsilon": _kv("attention.layer_norm_epsilon", 1e-5),
            "bos_token_id":     _kv("tokenizer.ggml.bos_token_id", 50256),
            "eos_token_id":     _kv("tokenizer.ggml.eos_token_id", 50256),
        }
        cfg_dict = {k: v for k, v in cfg_dict.items() if v is not None}
    else:
        # Default to Llama-compatible config
        n_heads    = _kv("attention.head_count", 8)
        n_kv_heads = _kv("attention.head_count_kv", n_heads)
        hidden     = _kv("embedding_length", 256)
        cfg_dict = {
            "model_type":                 "llama",
            "architectures":              ["LlamaForCausalLM"],
            "hidden_size":                hidden,
            "intermediate_size":          _kv("feed_forward_length", hidden * 4),
            "num_hidden_layers":          _kv("block_count", 6),
            "num_attention_heads":        n_heads,
            "num_key_value_heads":        n_kv_heads,
            "max_position_embeddings":    _kv("context_length", 4096),
            "rms_norm_eps":               _kv("attention.layer_norm_rms_epsilon", 1e-5),
            "vocab_size":                 _kv("vocab_size", 32000),
            "bos_token_id":               _kv("tokenizer.ggml.bos_token_id", 1),
            "eos_token_id":               _kv("tokenizer.ggml.eos_token_id", 2),
        }

    cfg_path = out_dir / "config.json"
    with open(cfg_path, "w", encoding="utf-8") as f:
        json.dump(cfg_dict, f, indent=2)
    _ok(f"config.json written ({cfg_path})")

    # ── Extract tensors ──────────────────────────────────────────────────
    _info("Extracting tensors (this may take a while) …")
    state_dict = {}
    tensors = list(reader.tensors)
    total   = len(tensors)

    for i, tensor in enumerate(tensors):
        try:
            import numpy as np
            data = np.array(tensor.data, copy=True)
            # Dequantise to float32 if needed
            if data.dtype not in (np.float16, np.float32, np.float64):
                data = data.astype(np.float32)
            state_dict[tensor.name] = torch.from_numpy(data)
        except Exception as exc:
            _warn(f"Skipping tensor '{tensor.name}': {exc}")
        _write_progress(int((i + 1) / total * 85), f"tensor {i+1}/{total}")
        if (i + 1) % 20 == 0:
            sys.stdout.write(f"\r    Extracted {i+1}/{total} tensors …")
            sys.stdout.flush()

    sys.stdout.write("\n")
    _info(f"Extracted {len(state_dict)} tensors")

    # ── Save weights ─────────────────────────────────────────────────────
    if ST_AVAILABLE and state_dict:
        wt_path = out_dir / "model.safetensors"
        st.save_file(state_dict, str(wt_path))
        _ok(f"model.safetensors written ({_fmt_size(wt_path)})")
    elif TORCH_AVAILABLE and state_dict:
        wt_path = out_dir / "pytorch_model.bin"
        torch.save(state_dict, str(wt_path))
        _ok(f"pytorch_model.bin written ({_fmt_size(wt_path)})")
    else:
        _warn("No weight file written — torch/safetensors unavailable")

    # ── Write tokenizer stub ─────────────────────────────────────────────
    # Copy GPT2 tokenizer as a safe base if no tokenizer data in GGUF
    tok_cfg = {"model_type": "gpt2" if "gpt2" in arch else "llama"}
    with open(out_dir / "tokenizer_config.json", "w", encoding="utf-8") as f:
        json.dump(tok_cfg, f, indent=2)

    _write_progress(100, f"Decompressed: {Path(gguf_path).name}")
    _write_art("DECOMPRESS COMPLETE", Path(gguf_path).name,
               f"→ {out_dir.name}", "100%")
    _write_chat("SYS", f"decompressed: {Path(gguf_path).name} -> {out_dir}")
    return True

def run_decompress():
    _banner()
    print("\n\033[1;33m  DECOMPRESS — GGUF → HuggingFace (train-ready)\033[0m")
    _hr()
    ggufs = scan_gguf_models()
    if not ggufs:
        _err("No GGUF files found. Check AIDev/models/ and session.noq/models/")
        input("  [Enter] return  ")
        return

    items = list(ggufs.items())
    for i, (path, label) in enumerate(items, 1):
        meta = _read_gguf_meta(path)
        size = _fmt_size(path)
        mt   = _fmt_mtime(path)
        print(f"  \033[1m{i:2d}.\033[0m  {Path(path).name}")
        print(f"        arch:{meta['arch']:<14} quant:{meta['quant']:<8} "
              f"ctx:{meta['context']:<8} size:{size:<8} mod:{mt}")
        print(f"        source: {label}")
        print()
    print("  \033[2m 0.   Back\033[0m")

    try:
        choice = int(input("\n  Select GGUF to decompress [0 to cancel]: ").strip())
    except ValueError:
        return
    if choice == 0 or choice > len(items):
        return

    gguf_path, label = items[choice - 1]
    gguf_name = Path(gguf_path).stem.replace("(Active)", "").strip("_- ")
    meta = _read_gguf_meta(gguf_path)

    print(f"\n  Selected: \033[1m{Path(gguf_path).name}\033[0m  "
          f"({meta['arch']}, {meta['quant']})")

    # Suggest output dir name
    default_out = str(NOQ_MODELS / f"hf_{gguf_name}_decompressed")
    out_input   = input(f"  Output HF dir [{default_out}]: ").strip()
    out_dir     = out_input if out_input else default_out

    print(f"\n  \033[1;33mDecompressing → {Path(out_dir).name} …\033[0m")
    _write_art("DECOMPRESSING", Path(gguf_path).name, "→ HuggingFace", "0%")
    _write_chat("SYS", f"decompress: {Path(gguf_path).name} -> {out_dir}")

    success = _decompress_gguf_to_hf(gguf_path, out_dir)
    if success:
        size = _fmt_size(out_dir)
        _ok(f"HF checkpoint ready: {out_dir}  ({size})")
        print()
        _info("This directory can now be used as MODEL_DIR in train_m_K_e.py")
        _info("or as a model path in chat_and_display_interactivev3.py.")
    else:
        _err("Decompression failed. Check output above for details.")

    input("\n  [Enter] return to menu  ")

# ── MAIN MENU ─────────────────────────────────────────────────────────────────
def main():
    _write_art("KNOWLEDGE SHELL", "Model Conversion Conduit", "HF <-> GGUF")

    while True:
        _banner()
        _check_deps()

        # Quick inventory summary
        ggufs = scan_gguf_models()
        hfs   = scan_hf_models()
        print(f"\n  \033[2mOrchestrator sees {len(ggufs)} GGUF(s)  ·  "
              f"Train/Chat sees {len(hfs)} HF checkpoint(s)\033[0m")

        print("\n\033[1;36m  ─── MAIN MENU ───────────────────────────────────────────\033[0m")
        print("   1.  \033[1mDecompress\033[0m  GGUF → HuggingFace  "
              "(production → train-ready)")
        print("   2.  \033[1mBuild\033[0m       HuggingFace → GGUF  "
              "(train-ready → production)")
        print("   3.  \033[1mStatus\033[0m      Full model inventory")
        print("   0.  Exit")
        print("\033[1;36m  ──────────────────────────────────────────────────────────\033[0m")

        choice = input("\n  Choice: ").strip()

        if choice == "1":
            run_decompress()
        elif choice == "2":
            run_build()
        elif choice == "3":
            show_status()
        elif choice in ["0", "q", "exit", "quit"]:
            _write_art("KNOWLEDGE SHELL", "Session ended.")
            print("\n  Exiting model conversion shell.\n")
            break
        else:
            _warn("Invalid choice.")
            time.sleep(0.8)

if __name__ == "__main__":
    main()

