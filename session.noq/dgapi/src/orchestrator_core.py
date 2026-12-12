#!/usr/bin/env python3.12
import os
import sys
import re
import time
import shutil
import threading
import subprocess
import shlex
import socket
import traceback
import json
import urllib.request
import urllib.error
import random
from pathlib import Path

# Hold the window open if imports fail
try:
    try: import psutil; PSUTIL = True
    except ImportError: PSUTIL = False

    try: import termios; TERMIOS_AVAILABLE = True
    except ImportError: TERMIOS_AVAILABLE = False

    import litellm
    from litellm import completion
    from litellm.exceptions import RateLimitError, APIError

    try: import pypdf; PYPDF_AVAILABLE = True
    except ImportError: PYPDF_AVAILABLE = False

    try: from PIL import Image; PIL_AVAILABLE = True
    except ImportError: PIL_AVAILABLE = False

    # -------------------------------------------------------------------------
    # PURPOSE-RELATIVE MODEL COMPATIBILITY
    # -------------------------------------------------------------------------
    def classify_model_compatibility(path, purpose="orchestrator"):
        """Return compatible/incompatible/unknown without equating UNKNOWN with NO."""
        p = Path(path)
        try:
            if p.stat().st_size < 32:
                return "unknown", "file too small; incomplete/corrupt download is possible"
            with p.open("rb") as fh:
                if fh.read(4) != b"GGUF":
                    return "unknown", "GGUF magic missing; file may be damaged, partial, renamed, or another format"
        except OSError as exc:
            return "unknown", str(exc)
        name = p.name.lower()
        visual = ("image","vision","diffusion","sdxl","flux","video","multimodal","clip","vae","mmproj")
        text = ("llama","gpt","mistral","phi","text","instruct","chat")
        if purpose == "orchestrator":
            if any(k in name for k in visual): return "incompatible", "recognized visual-oriented marker"
            if any(k in name for k in text): return "compatible", "recognized text-oriented marker"
            return "unknown", "valid GGUF; Orchestrator compatibility not established"
        if any(k in name for k in visual): return "compatible", "recognized visual-oriented marker"
        if any(k in name for k in text): return "incompatible", "recognized text-oriented marker"
        return "unknown", "valid GGUF; Generator compatibility not established"

    # -------------------------------------------------------------------------
    # DIRECTORY TAXONOMY
    # -------------------------------------------------------------------------
    # PATH CONTRACT:
    # The wrapper exports the real AItech root and its internal AIDev directory.
    # Fall back to this file's known generated location if run directly.
    AITECH_ROOT = Path(
        os.environ.get(
            "AITECH_ROOT",
            str(Path(__file__).resolve().parents[3])
        )
    ).resolve()

    ROOT_DIR = Path(
        os.environ.get(
            "AIDEV_ROOT",
            str(AITECH_ROOT / "AIDev")
        )
    ).resolve()

    # Shared PROGRAMMER/PROG workspace. This is AItech/code, not AIDev.
    CODE_ROOT = AITECH_ROOT / "code"
    CODE_SOURCE = CODE_ROOT / "source"
    CODE_CONFIGURE = CODE_ROOT / "configure"
    CODE_BUILD = CODE_ROOT / "build"
    CODE_PROGRAM = CODE_ROOT / "program"
    CODE_COMMENTS = CODE_ROOT / "comments"
    PROGRAMMER_PREFS = CODE_ROOT / "programmer.prefs"
    for _p in (CODE_SOURCE, CODE_CONFIGURE, CODE_BUILD, CODE_PROGRAM, CODE_COMMENTS):
        _p.mkdir(parents=True, exist_ok=True)


    PROMPTS_TXT = AITECH_ROOT / "session.noq" / "dgapi" / "prompts.txt"

    def _load_qwen_prompt_file(path=PROMPTS_TXT):
        cfg, prompts = {}, {}
        current = None
        try:
            for raw in path.read_text(encoding="utf-8", errors="ignore").splitlines():
                stripped = raw.strip()
                if stripped.startswith("[prompt:") and stripped.endswith("]"):
                    current = stripped[len("[prompt:"):-1].strip().upper(); prompts[current] = []; continue
                if stripped == "[/prompt]": current = None; continue
                if current is not None: prompts[current].append(raw); continue
                if stripped and not stripped.startswith("#") and "=" in raw:
                    k, v = raw.split("=", 1); cfg[k.strip().upper()] = v.strip()
        except OSError:
            pass
        return cfg, {k:"\n".join(v).strip() for k,v in prompts.items()}

    PROMPT_CONFIG, PROMPT_HEADERS = _load_qwen_prompt_file()
    def _ocfg_int(name, default, lo, hi):
        try: v=int(PROMPT_CONFIG.get(name, default))
        except (TypeError, ValueError): v=int(default)
        return max(lo, min(hi, v))
    def _ocfg_float(name, default, lo, hi):
        try: v=float(PROMPT_CONFIG.get(name, default))
        except (TypeError, ValueError): v=float(default)
        return max(lo, min(hi, v))
    def _oprompt(name, fallback):
        return PROMPT_HEADERS.get(name.upper(), "").strip() or fallback

    QWEN_COLLISION_MAX_CFG = _ocfg_int("QWEN_COLLISION_MAX_TOKENS", 40, 8, 256)
    QWEN_ARCHIVIST_MAX_CFG = _ocfg_int("QWEN_ARCHIVIST_MAX_TOKENS", 1200, 64, 16384)
    QWEN_COLLISION_TEMPERATURE_CFG = _ocfg_float("QWEN_COLLISION_TEMPERATURE", 0.1, 0.0, 1.0)
    QWEN_MAP_CONTEXT_ENABLED_CFG = bool(_ocfg_int("QWEN_MAP_CONTEXT_ENABLED", 1, 0, 1))
    QWEN_MAP_CONTEXT_MAX_CHARS_CFG = _ocfg_int("QWEN_MAP_CONTEXT_MAX_CHARS", 40000, 1024, 131072)
    QWEN_LOCAL_PORT_CFG = _ocfg_int("QWEN_LOCAL_PORT", 5678, 1, 65535)
    QWEN_LOCAL_IP_CFG = str(PROMPT_CONFIG.get("QWEN_LOCAL_IP", "127.0.0.1") or "127.0.0.1").strip()

    NOQ_DIR = Path(
        os.environ.get(
            "AITECH_NOQ_DIR",
            str(AITECH_ROOT / "session.noq")
        )
    ).resolve()

    CHATART = str(NOQ_DIR / "chatart.txt")
    DGAPI_DIR = str(NOQ_DIR / "dgapi")
    CPU_DIR  = os.path.join(DGAPI_DIR, "cpu")
    GPU_DIR  = os.path.join(DGAPI_DIR, "gpu")

    # ── SHARED DATA PATHS (mirrored from chat_and_display for EGR / swap archivist) ──
    # The orchestrator can read/write swap.txt and trash.xtx so the two engines
    # share the same paging and entropy-sink contracts without duplicating files.
    MEMORY_DIR    = str(NOQ_DIR / "data" / "memory")
    SWAP_FILE     = os.path.join(DGAPI_DIR, "swap.txt")
    TRASH_XTX     = os.path.join(MEMORY_DIR, "trash.xtx")
    EGR_LEDGER_JSON    = os.path.join(DGAPI_DIR, "system", "egr_ledger.json")
    # Any orchestrator route to trash requests an immediate maintenance Wake pass.
    trash_wake_requested = threading.Event()
    # Shared write ledger — both engines append entries here so the
    # orchestrator can detect and resolve cross-engine write collisions.
    COLLISION_LEDGER = os.path.join(DGAPI_DIR, "system", "write_ledger.json")

    os.makedirs(MEMORY_DIR, exist_ok=True)

    ORCHESTRATOR_QWEN_MAP_FILES = [
        ("library architecture", NOQ_DIR / "data" / "alphabet" / "library_architecture.txt"),
        ("token decomposition", NOQ_DIR / "data" / "alphabet" / "token_decomposition.txt"),
        ("intake policy", NOQ_DIR / "data" / "alphabet" / "intake_policy.txt"),
        ("world boundary", NOQ_DIR / "data" / "alphabet" / "world_boundary.txt"),
        ("IO economy", NOQ_DIR / "data" / "alphabet" / "io_economy.txt"),
        ("dgapi duality", NOQ_DIR / "data" / "alphabet" / "dgapi_duality.txt"),
        ("orchestrator admin", NOQ_DIR / "data" / "alphabet" / "orchestrator_admin.txt"),
        ("character catalog", NOQ_DIR / "data" / "alphabet" / "character_map.txt"),
        ("computation age", NOQ_DIR / "data" / "alphabet" / "computation_age.txt"),
        ("DGA evolving container", NOQ_DIR / "data" / "alphabet" / "dga_container.txt"),
        ("self tools / actions", NOQ_DIR / "data" / "alphabet" / "self_tools.txt"),
        ("operating modes", NOQ_DIR / "data" / "alphabet" / "operating_modes.txt"),
        ("interface relationships", NOQ_DIR / "data" / "alphabet" / "interface_relationships.txt"),
        ("environment", NOQ_DIR / "data" / "alphabet" / "environment_graph.txt"),
        ("standard / stan", NOQ_DIR / "data" / "alphabet" / "standard_mode.txt"),
        ("programmer / prog", NOQ_DIR / "data" / "alphabet" / "programmer_mode.txt"),
        ("memory semantics", NOQ_DIR / "data" / "alphabet" / "memory_semantics.txt"),
        ("gentext semantics", NOQ_DIR / "data" / "alphabet" / "gentext_semantics.txt"),
        ("triage semantics", NOQ_DIR / "data" / "alphabet" / "triage_semantics.txt"),
        ("model selector", NOQ_DIR / "data" / "alphabet" / "model_selector.txt"),
        ("plugin / trash", NOQ_DIR / "data" / "alphabet" / "plugin_system.txt"),
        ("hardware ledgers", NOQ_DIR / "data" / "alphabet" / "hardware_ledgers.txt"),
        ("IPC / daemon", NOQ_DIR / "data" / "alphabet" / "ipc_daemon.txt"),
        ("modality outputs", NOQ_DIR / "data" / "alphabet" / "modality_outputs.txt"),
        ("live training", NOQ_DIR / "data" / "alphabet" / "live_training.txt"),
        ("memory weights", NOQ_DIR / "data" / "alphabet" / "memory_weights.txt"),
        ("reclassification", NOQ_DIR / "data" / "alphabet" / "reclassification.txt"),
        ("system files", NOQ_DIR / "data" / "alphabet" / "system_files.txt"),
        ("developmental reasoning", NOQ_DIR / "data" / "alphabet" / "developmental_reasoning.txt"),
        ("input registers", NOQ_DIR / "data" / "alphabet" / "input_registers.txt"),
        ("linguistic scaffolding", NOQ_DIR / "data" / "alphabet" / "linguistic_scaffolding.txt"),
        ("school scaffolding", NOQ_DIR / "data" / "alphabet" / "school_scaffolding.txt"),
        ("source interpretation", NOQ_DIR / "data" / "alphabet" / "source_interpretation.txt"),
        ("training territory / includes", NOQ_DIR / "data" / "alphabet" / "training_territory.txt"),
        ("storage environment", NOQ_DIR / "data" / "alphabet" / "storage_environment.txt"),
        ("system interoperability", NOQ_DIR / "data" / "alphabet" / "system_interoperability.txt"),
        ("general topics", NOQ_DIR / "data" / "alphabet" / "general_topics.txt"),
        ("topic learning", NOQ_DIR / "data" / "alphabet" / "topic_learning.txt"),
        ("language forms", NOQ_DIR / "data" / "alphabet" / "language_forms.txt"),
        ("dimensional math", NOQ_DIR / "data" / "num" / "dimensional_math.txt"),
        ("dimensional shading", NOQ_DIR / "data" / "hex" / "dimensional_shading.txt"),
        ("multimodal sensory", NOQ_DIR / "data" / "hexabet" / "multimodal_sensory.txt"),
    ]


    # -------------------------------------------------------------------------
    # CURRENT LAUNCHER SELF-SOURCE / CONTRIBUTOR PROVENANCE (v0.1.43)
    # -------------------------------------------------------------------------
    AITECH_LAUNCH_SCRIPT = os.environ.get("AITECH_LAUNCH_SCRIPT", "").strip()
    AITECH_RUNNING_VERSION = os.environ.get("AITECH_VERSION", "").strip()
    AITECH_RUNNING_DEVNAME = os.environ.get("AITECH_DEVNAME", "").strip()
    AITECH_RUNNING_FILENAME = os.environ.get("AITECH_REVISION_FILENAME", "").strip()

    def _oc_self_question(text):
        q=(" "+str(text or "").lower()+" ")
        phrases=(
            " yourself"," about you"," what are you"," who are you"," what can you do",
            " your features"," your functionality"," your capabilities"," your version",
            " current version"," aitech version"," aitech script"," this script",
            " your source"," your code"," how do you "," how does aitech"," prog mode",
            " programmer mode"," standard mode"," stan mode"," sensory"," headset",
            " vision"," memory system"," training mode"," gguf"," configure<",
            " compile<"," build<"," test<"," list<"," who contributed"," contributor",
            " who made"," who added"," who implemented"," who could best help",
            " best help solve"," ask for assistance"," assistance order"
        )
        return any(p in q for p in phrases)

    def _oc_read_launcher_source():
        path=AITECH_LAUNCH_SCRIPT
        if not path or not Path(path).is_file():
            return "", path
        try:
            return Path(path).read_text(encoding="utf-8",errors="ignore"), path
        except OSError:
            return "", path

    # Routed plugin bridge. Plugin headers are data contracts, not authority by discovery.
    ORCHESTRATOR_PLUGIN_ROOT = NOQ_DIR / "data" / "plugins"

    def _oc_plugin_header(path):
        meta = {}
        try:
            with open(path, "r", encoding="utf-8", errors="ignore") as f:
                for i, line in enumerate(f):
                    if i >= 64:
                        break
                    raw = line.strip().lstrip("#").strip()
                    if "=" not in raw:
                        continue
                    k, v = raw.split("=", 1)
                    k = k.strip().upper()
                    if k.startswith("AITECH_PLUGIN_") or k.startswith("PLUGIN_") or k.startswith("BRIDGE_"):
                        meta[k.replace("AITECH_", "")] = v.strip().strip('"\'')
        except OSError:
            pass
        return meta

    def orchestrator_plugin_inventory():
        rows = []
        if not ORCHESTRATOR_PLUGIN_ROOT.exists():
            return rows
        for path in sorted(ORCHESTRATOR_PLUGIN_ROOT.rglob("*.code")):
            meta = _oc_plugin_header(path)
            rows.append({"name": path.stem, "path": str(path), "target": meta.get("PLUGIN_TARGET", "LEGACY"), "class": meta.get("PLUGIN_CLASS", "LEGACY"), "bridge": meta.get("BRIDGE_EXPORT", "NO").upper() in ("YES", "TRUE", "1"), "bridge_name": meta.get("BRIDGE_NAME", path.stem)})
        return rows

    def orchestrator_execute_plugin(plugin_name, args="", timeout=30, bridge=False):
        """Execute an orchestrator-native plugin or an explicitly exported bridge capability."""
        for row in orchestrator_plugin_inventory():
            native = row["target"].upper() == "ORCHESTRATOR"
            exported = row["bridge"] and row["bridge_name"] == plugin_name
            if not ((native and row["name"] == plugin_name) or (bridge and exported)):
                continue
            try:
                os.chmod(row["path"], 0o755)
                env = os.environ.copy()
                env["AITECH_PLUGIN_CALLER"] = "ORCHESTRATOR"
                env["AITECH_PLUGIN_NATIVE_TARGET"] = row["target"]
                env["AITECH_PLUGIN_BRIDGE_CALL"] = "1" if bridge else "0"
                cmd = [row["path"]] + (args.split() if args else [])
                r = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout, env=env)
                return (r.stdout.strip() or r.stderr.strip() or "[Executed with no output]")
            except Exception as e:
                return f"[Plugin error: {e}]"
        return f"[Plugin '{plugin_name}' is not native to orchestrator or explicitly bridge-exported]"

    def orchestrator_contributor_provenance():
        """Parse revision/devname feature provenance from the launched AItech header/changelog."""
        source,path=_oc_read_launcher_source()
        if not source:
            return []
        header=source[:30000]
        # Current revision origin from title/header.
        current_dev=""
        current_version=""
        mdev=re.search(r"(?mi)^#\s*Development origin:\s*(.+?)\s*$",header)
        mver=re.search(r"(?mi)^#\s*Current revision:\s*(v[0-9.]+)\s*$",header)
        if mdev: current_dev=mdev.group(1).strip()
        if mver: current_version=mver.group(1).strip()
        rows=[]
        # Changelog entries may optionally include an explicit -(devname).
        # If absent, current revision inherits current Development origin; historical
        # entries remain origin=unknown rather than fabricating attribution.
        for mm in re.finditer(
            r"(?m)^#\s*(v[0-9.]+)(?:\s*-\s*([A-Za-z0-9_.+-]+))?\s+(.+?)(?=\n#\s*(?:v[0-9.]+|Earlier\b|={3,})|\Z)",
            header,
            re.S
        ):
            version=mm.group(1).strip()
            explicit=(mm.group(2) or "").strip()
            desc=" ".join(x.strip(" #\t") for x in mm.group(3).splitlines()).strip()
            dev=explicit or (current_dev if version==current_version else "unknown")
            rows.append({"version":version,"devname":dev,"feature":desc})
        return rows

    def orchestrator_contributor_reference(query="", max_chars=7000):
        rows=orchestrator_contributor_provenance()
        if not rows:
            return "[AItech contributor provenance unavailable from current launcher.]"
        qwords=set(re.findall(r"[a-z0-9_+-]{3,}",str(query or "").lower()))
        scored=[]
        for row in rows:
            hay=(row["feature"]+" "+row["version"]+" "+row["devname"]).lower()
            score=sum(1 for w in qwords if w in hay)
            scored.append((score,row))
        scored.sort(key=lambda x:(x[0],x[1]["version"]),reverse=True)
        lines=[
            "[AItech contributor / feature provenance]",
            "Use only explicit devname attribution when available. origin=unknown means do not guess.",
            "This provenance may be used to recommend an assistance order when the user asks which LLM/developer should help.",
        ]
        for score,row in scored[:16]:
            lines.append(f"{row['version']} | origin={row['devname']} | relevance={score} | {row['feature']}")
        return "\n".join(lines)[:max_chars]

    def orchestrator_self_source_reference(query="", max_chars=16000):
        if not _oc_self_question(query):
            return ""
        source,path=_oc_read_launcher_source()
        identity=(
            "[AItech CURRENT runtime self-source]\n"
            f"version={AITECH_RUNNING_VERSION or 'unknown'}\n"
            f"development_origin={AITECH_RUNNING_DEVNAME or 'unknown'}\n"
            f"canonical_filename={AITECH_RUNNING_FILENAME or 'unknown'}\n"
            f"launched_from={path or 'unavailable'}\n"
            "Authority: this launched source outranks archived/training revisions for CURRENT functionality. "
            "Historical scripts are developmental ancestry/reference only.\n"
        )
        if not source:
            return identity+"[Launcher source unavailable for scanning.]"
        budget=max(1024,min(40000,int(max_chars)))
        header=source[:min(9000,budget//2)]
        words=[]
        for word in re.findall(r"[A-Za-z_][A-Za-z0-9_:+<>\-]{2,}",str(query or "").lower()):
            if word not in {"what","does","your","you","the","this","that","with","about","from","have","can","are","how","its"} and word not in words:
                words.append(word)
        low=source.lower(); windows=[]; seen=set()
        for word in words[:12]:
            pos=0; hits=0
            while hits<3:
                at=low.find(word,pos)
                if at<0: break
                a=max(0,at-700); b=min(len(source),at+700); key=(a//300,b//300)
                if key not in seen:
                    seen.add(key); windows.append(source[a:b])
                hits+=1; pos=at+len(word)
        result=identity+"\n--- current source header / feature index ---\n"+header
        if windows:
            result+="\n\n--- query-matched current-source windows ---\n"+"\n\n--- source window ---\n".join(windows)
        if any(x in str(query or "").lower() for x in ("contribut","who made","who added","who implemented","best help","assistance","which llm","ask for help")):
            result+="\n\n"+orchestrator_contributor_reference(query)
        return result[:budget]


    def orchestrator_qwen_map_reference():
        if not QWEN_MAP_CONTEXT_ENABLED_CFG:
            return ""
        budget = max(1024, min(131072, int(QWEN_MAP_CONTEXT_MAX_CHARS_CFG)))
        existing = [(label, Path(path)) for label, path in ORCHESTRATOR_QWEN_MAP_FILES if Path(path).is_file()]
        if not existing:
            return ""
        share = max(256, budget // len(existing))
        blocks, used = [], 0
        for label, path in existing:
            remaining = budget - used
            if remaining <= 0:
                break
            try:
                body = path.read_text(encoding="utf-8", errors="ignore")[:min(share, remaining)]
            except OSError:
                continue
            if not body:
                continue
            rel = os.path.relpath(str(path), str(NOQ_DIR))
            block = f"\n--- MAP: {label} | {rel} ---\n{body.strip()}\n"
            block = block[:remaining]
            blocks.append(block)
            used += len(block)
        if not blocks:
            return ""
        header = _oprompt(
            "QWEN_CAPABILITY_MAP",
            "Use these generated AItech TXT maps as operational reference; preserve provenance and distinguish native theory from external fact."
        )
        live_cfg, _ = _load_qwen_prompt_file()
        live_keys = [
            "QWEN_KOBOLDCPP_IP","QWEN_KOBOLDCPP_PORT","QWEN_OLLAMA_IP","QWEN_OLLAMA_PORT",
            "QWEN_LMSTUDIO_IP","QWEN_LMSTUDIO_PORT","QWEN_SILLYTAVERN_IP","QWEN_SILLYTAVERN_PORT",
            "QWEN_LOCAL_IP","QWEN_LOCAL_PORT","SENSORY_LEFT_EAR_TCP_IP","SENSORY_LEFT_EAR_TCP_PORT",
            "SENSORY_RIGHT_EAR_UDP_IP","SENSORY_RIGHT_EAR_UDP_PORT","SENSORY_MOUTH_HTTP_IP","SENSORY_MOUTH_HTTP_PORT",
            "VISION_LEFT_IMAGE_TCP_IP","VISION_LEFT_IMAGE_TCP_PORT","VISION_RIGHT_IMAGE_UDP_IP","VISION_RIGHT_IMAGE_UDP_PORT",
            "VISION_IMAGE_OUTPUT_TCP_IP","VISION_IMAGE_OUTPUT_TCP_PORT","VISION_IMAGE_OUTPUT_UDP_IP","VISION_IMAGE_OUTPUT_UDP_PORT",
            "VISION_VIDEO_HTTP_IP","VISION_VIDEO_HTTP_PORT","STANDARD_MODE_ENABLED","STANDARD_IMAGE_PROGRAM",
            "STANDARD_VIDEO_PROGRAM","STANDARD_AUDIO_PROGRAM","STANDARD_STT_PROGRAM","STANDARD_TTS_PROGRAM",
            "STANDARD_MEDIA_PROGRAM","STANDARD_IMAGE_ENDPOINT","STANDARD_VIDEO_ENDPOINT","STANDARD_AUDIO_ENDPOINT",
            "STANDARD_IMAGE_MODEL","STANDARD_VIDEO_MODEL","STANDARD_AUDIO_MODEL","STANDARD_IMAGE_COMMAND",
            "STANDARD_VIDEO_COMMAND","STANDARD_AUDIO_COMMAND","STANDARD_OUTPUT_DIR"
        ]
        live_lines = ["[AItech live routing configuration]"]
        for key in live_keys:
            value = str(live_cfg.get(key, "") or "").strip()
            if value:
                live_lines.append(f"{key} = {value}")
        live_lines.append("Configured program names are descriptive until a command/API adapter successfully returns a file.")
        try:
            prefs=_oc_prog_prefs()
            live_lines += [
                "[AItech orchestrator PROGRAMMER/PROG state]",
                f"developer_flow = {'PAUSED' if developer_flow_paused else 'RUNNING'}",
                f"programmer_mode = {'ON' if programmer_mode_enabled else 'OFF'}",
                f"code_root = {CODE_ROOT}",
                f"active_project = {active_programmer_project or ''}",
            ]
            for language,layout in prefs.items():
                live_lines.append(
                    f"prefs[{language}] source={layout.get('source',[])} configure={layout.get('configure',[])} "
                    f"build={layout.get('build',[])} program={layout.get('program',[])} comments={layout.get('comments',[])} "
                    f"qwen_prompt={layout.get('qwen prompt','')} active_projects={layout.get('active projects',[])}"
                )
            if active_programmer_project:
                live_lines.append(f"active_project_metrics = {_oc_prog_ledger(active_programmer_project)}")
        except Exception:
            pass
        return header + "\n" + "".join(blocks) + "\n" + "\n".join(live_lines)

    # The selected GGUF is filesystem-visible through its (Active) suffix.
    # The orchestrator records the path even though LiteLLM's current Qwen route
    # remains a separate runtime until an explicit GGUF loader/server is attached.
    active_gguf_env = os.environ.get("AITECH_ACTIVE_GGUF", "").strip()
    ACTIVE_GGUF_PATH = Path(active_gguf_env).resolve() if active_gguf_env else None
    ACTIVE_GGUF_NAME = ACTIVE_GGUF_PATH.name if ACTIVE_GGUF_PATH else "None"

    MEMORY_SCHEMA_PATH = Path(
        os.environ.get(
            "AITECH_MEMORY_SCHEMA",
            str(NOQ_DIR / "dgapi" / "system" / "memory_schema.json")
        )
    )
    MEMORY_WEIGHTS_PATH = Path(
        os.environ.get(
            "AITECH_MEMORY_WEIGHTS",
            str(NOQ_DIR / "data" / "memory" / "weights.txt")
        )
    )

    semantic_memory_enabled = os.environ.get("AITECH_SEMANTIC_MEMORY", "0") == "1"
    try:
        with open(MEMORY_SCHEMA_PATH, "r", encoding="utf-8") as f:
            MEMORY_SEMANTICS = json.load(f).get("files", {})
        semantic_memory_enabled = True
    except Exception:
        MEMORY_SEMANTICS = {}

    last_memory_read = "none"
    last_memory_store = "none"
    KOBOLDCPP_URL = os.environ.get("AITECH_KOBOLDCPP_URL", "").rstrip("/")
    SILLYTAVERN_URL = os.environ.get("AITECH_SILLYTAVERN_URL", "").rstrip("/")
    DIRECT_GGUF_MODE = os.environ.get("AITECH_DIRECT_GGUF", "0") == "1"

    SHARED_DIR = ROOT_DIR / "Shared_Projects"
    AITECH_DIR = AITECH_ROOT

    COMPANION_DIR = SHARED_DIR / "Companion_Manual"
    NOTEBOOKS_DIR = COMPANION_DIR / "notebooks"
    REF_MANUAL_PATH = COMPANION_DIR / "REFERENCE_MANUAL.md"
    TRAIN_BUFFER_DIR = ROOT_DIR / "training" / "alphabet"
    TRANSCRIPT_PATH = SHARED_DIR / "chat_transcript.md"

    AIDEV_MODELS_DIR = ROOT_DIR / "models"
    LOCAL_DIR = ROOT_DIR / "Local"
    GEMINI_DIR = ROOT_DIR / "Gemini"
    CLAUDE_DIR = ROOT_DIR / "Claude"
    CHATGPT_DIR = ROOT_DIR / "ChatGPT"

    for d in [
        ROOT_DIR, SHARED_DIR, COMPANION_DIR, NOTEBOOKS_DIR, TRAIN_BUFFER_DIR,
        AIDEV_MODELS_DIR, LOCAL_DIR, GEMINI_DIR, CLAUDE_DIR, CHATGPT_DIR
    ]:
        d.mkdir(parents=True, exist_ok=True)

    if not REF_MANUAL_PATH.exists():
        REF_MANUAL_PATH.write_text(
            "# AI Virtual Companion Reference Manual & Tool Index\n\n"
            "This dynamic manual maintains learned tools, binary architectures, and workflow methods.\n\n"
            "## Index of Tools & Methods\n",
            encoding="utf-8"
        )

    if not TRANSCRIPT_PATH.exists():
        TRANSCRIPT_PATH.write_text("# AIDev Chat Transcript\n\n", encoding="utf-8")

    # -------------------------------------------------------------------------
    # COMPATIBILITY HOOKS (GUI & CPU CLUTCH)
    # -------------------------------------------------------------------------
    def update_gui_chat(role, text, max_lines=50):
        os.makedirs(NOQ_DIR, exist_ok=True)
        try:
            lines = []
            if os.path.exists(CHATART):
                with open(CHATART, "r", encoding="utf-8") as f: lines = f.readlines()
            clean_text = text.replace('\n', ' | ')
            lines.append(f"[{role}] {clean_text}\n")
            if len(lines) > max_lines: lines = lines[-max_lines:]
            with open(CHATART, "w", encoding="utf-8") as f: f.writelines(lines)
        except Exception: pass

    def check_cpu_clutch():
        global ui_paused, idle_daemon_running
        cpu_ledger = os.path.join(CPU_DIR, "kqkkqq.txt")
        if not os.path.exists(cpu_ledger): return False
        try:
            with open(cpu_ledger, "r", encoding="utf-8") as f:
                content = f.read()
            if "[axed]" in content:
                if not getattr(sys.modules[__name__], 'axed_flagged', False):
                    with ui_lock:
                        sys.stdout.write(f"\r\033[K\n\033[0;31m[!] CLOUD ORCHESTRATOR HALTED: Local CPU Clutch dropped.\033[0m\n")
                        sys.stdout.flush()
                    ui_paused = True
                    idle_daemon_running = False
                    globals()['axed_flagged'] = True
                return True
        except: pass
        return False

    # -------------------------------------------------------------------------
    # MODEL DEFINITIONS & GLOBAL STATE
    # -------------------------------------------------------------------------
    LOCAL_MODEL = "ollama_chat/qwen2.5-coder:7b"
    ARCHITECT_MODEL = "gemini/gemini-2.5-flash"
    REFACTOR_MODEL = "anthropic/claude-3-5-sonnet-20241022"
    DEBUGGER_MODEL = "openai/gpt-4o"

    MODEL_CONFIGS = {
        LOCAL_MODEL: {"name": "Qwen", "dir": LOCAL_DIR, "context_file": "CONVENTIONS.md", "api_base": "http://127.0.0.1:11434"},
        ARCHITECT_MODEL: {"name": "Gemini", "dir": GEMINI_DIR, "context_file": "GEMINI.md", "api_base": None},
        REFACTOR_MODEL: {"name": "Claude", "dir": CLAUDE_DIR, "context_file": "CLAUDE.md", "api_base": None},
        DEBUGGER_MODEL: {"name": "ChatGPT", "dir": CHATGPT_DIR, "context_file": "CONVENTIONS.md", "api_base": None}
    }

    litellm.set_verbose = False
    active_cloud_models = {}

    fg_tokens_total = 0
    bg_tokens_total = 0
    daemon_status = "STOPPED"  # daemon waits for "go" command before cycling
    manual_trigger = False
    idle_daemon_running = False  # starts paused; "go" enables, "stop" disables
    auto_stop_timer = None       # threading.Timer set by "m N" command
    last_user_activity = time.time()
    header_expanded = False
    ui_paused = False 

    conversation_history = []
    ui_lock = threading.Lock()

    # ── IDLE ENGINE STATE ──────────────────────────────────────────────────────
    # idle_speed_multiplier: scales the daemon heartbeat (metabolic rate).
    # idle_cycle_count: used to stagger the EGR/archivist/ponder ticks so they
    #   don't all fire on the same iteration.
    idle_speed_multiplier = 1.0
    idle_cycle_count = 0
    developer_flow_paused = False
    programmer_mode_enabled = False
    active_programmer_project = None

    def flush_input():
        if TERMIOS_AVAILABLE:
            try: termios.tcflush(sys.stdin, termios.TCIFLUSH)
            except Exception: pass

    def append_transcript(role, text):
        try:
            with open(TRANSCRIPT_PATH, "a", encoding="utf-8") as f:
                f.write(f"**{role}**: {text}\n\n---\n\n")
        except Exception:
            pass

    def semantic_spec(path_or_name):
        return MEMORY_SEMANTICS.get(os.path.basename(str(path_or_name)).lower(), {})

    def note_memory_io(action, path_or_name, what, why):
        global last_memory_read, last_memory_store
        filename = os.path.basename(str(path_or_name))
        msg = f"{filename} | {what} | WHY: {why}"
        if action == "read":
            last_memory_read = msg
        else:
            last_memory_store = msg

    def read_semantic_memory(path, what=None, why=None):
        spec = semantic_spec(path)
        role = spec.get("role", "UNCLASSIFIED")
        purpose = spec.get("purpose", "explicit semantic memory read")
        what = what or role
        why = why or purpose

        with open(path, "r", encoding="utf-8", errors="ignore") as f:
            content = f.read()

        note_memory_io("read", path, what, why)
        update_local_weight_ledger(path, content, multiplier=0.10, reason=what)
        publish_semantic_io_to_gui("ORCHESTRATOR MEMORY READ")
        return content

    # =========================================================================
    # WRITE COLLISION DETECTION & QWEN RESOLUTION
    # =========================================================================
    # CONTRACT:
    #   - Both engines log every semantic write to COLLISION_LEDGER (shared JSON).
    #   - A collision is only declared when two writes to the SAME FILE within
    #     COLLISION_WINDOW seconds carry DIFFERENT content on the SAME topic.
    #   - Identical content or different topics are NOT collisions.
    #   - On genuine collision: the training model (chat engine) is ground truth.
    #     Qwen acts as autocorrect: conflicting Qwen terms appear as (term)
    #     alongside the training model's version in the file.
    #
    # LEDGER ENTRY FORMAT:
    #   { "file": str, "content_head": str, "content_hash": str,
    #     "source": "chat_engine"|"orchestrator",
    #     "timestamp": float, "resolved": bool }

    COLLISION_WINDOW = 10.0   # seconds — writes within this window are compared
    _ledger_lock = threading.Lock()

    def _ledger_load():
        """Load the write ledger, pruning entries older than COLLISION_WINDOW * 6."""
        if not os.path.exists(COLLISION_LEDGER):
            return []
        try:
            with open(COLLISION_LEDGER, "r", encoding="utf-8") as f:
                entries = json.load(f)
            cutoff = time.time() - (COLLISION_WINDOW * 6)
            return [e for e in entries if e.get("timestamp", 0) > cutoff]
        except Exception:
            return []

    def _ledger_save(entries):
        tmp = COLLISION_LEDGER + ".tmp"
        os.makedirs(os.path.dirname(COLLISION_LEDGER), exist_ok=True)
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(entries, f, indent=2)
        os.replace(tmp, COLLISION_LEDGER)

    def _content_hash(text):
        import hashlib
        return hashlib.md5(text.encode("utf-8", errors="ignore")).hexdigest()[:12]

    def log_write_to_ledger(file_path, content, source):
        """
        Record a semantic file write in the shared collision ledger.
        Called by append_semantic_memory (orchestrator) and should also be
        called by append_memory_file in chat_and_display_interactivev3.py
        with source='chat_engine'.
        """
        entry = {
            "file":         str(file_path),
            "content_head": content[:300],
            "content_hash": _content_hash(content),
            "source":       source,
            "timestamp":    time.time(),
            "resolved":     False,
        }
        with _ledger_lock:
            entries = _ledger_load()
            entries.append(entry)
            _ledger_save(entries)

    def _qwen_collision_check(file_path, content_local, content_qwen):
        """
        Ask Qwen to compare two writes to the same file.

        Returns one of three verdicts:
          DIFFERENT_TOPIC   — not a collision, both writes are valid additions
          SAME_TOPIC_AGREE  — same fact stated consistently, no conflict
          SAME_TOPIC_CONFLICT:<local_term>:<qwen_term>
                            — genuine conflict; terms are the specific words
                              that differ so autocorrect can target them
        """
        collision_header = _oprompt(
            "COLLISION_DETECTOR",
            "You are a semantic collision detector. Given two text fragments written to the same memory file, decide if they conflict."
        )
        prompt = (
            f"<|im_start|>system\n{collision_header}\n"
            "Reply with EXACTLY one of:\n"
            "  DIFFERENT_TOPIC\n"
            "  SAME_TOPIC_AGREE\n"
            "  SAME_TOPIC_CONFLICT:<training_model_term>:<qwen_term>\n"
            "where the terms are the specific conflicting words/values only.\n"
            "No explanation. One line.<|im_end|>\n"
            "<|im_start|>user\n"
            f"FILE: {os.path.basename(str(file_path))}\n\n"
            f"TRAINING MODEL WROTE:\n{content_local[:400]}\n\n"
            f"ORCHESTRATOR (QWEN) WROTE:\n{content_qwen[:400]}<|im_end|>\n"
            "<|im_start|>assistant\n"
        )
        try:
            if KOBOLDCPP_URL and not DIRECT_GGUF_MODE:
                verdict = koboldcpp_generate(prompt, max_length=QWEN_COLLISION_MAX_CFG, temperature=QWEN_COLLISION_TEMPERATURE_CFG)
            else:
                res = completion(
                    model=LOCAL_MODEL,
                    messages=[{"role": "user", "content": prompt}],
                    api_base=MODEL_CONFIGS[LOCAL_MODEL]["api_base"]
                )
                verdict = res.choices[0].message.content.strip()
            return verdict.strip().split("\n")[0].strip()
        except Exception:
            return "DIFFERENT_TOPIC"

    def _apply_autocorrect(file_path, local_term, qwen_term):
        """
        Edit the file so the training model's term remains authoritative and
        Qwen's conflicting term appears in parentheses alongside it.

        Example: local_term="8192"  qwen_term="16384"
          Before: "The context size is 8192 tokens."
          After:  "The context size is 8192 (16384) tokens."

        Only the first occurrence of local_term is modified to avoid cascading
        edits across a large file.
        """
        if not os.path.exists(file_path):
            return False
        try:
            with open(file_path, "r", encoding="utf-8", errors="ignore") as f:
                body = f.read()
            if local_term not in body:
                return False
            # Insert Qwen's term in parentheses after the local model's term
            corrected = body.replace(
                local_term,
                f"{local_term} ({qwen_term})",
                1  # first occurrence only
            )
            tmp = str(file_path) + ".collision_tmp"
            with open(tmp, "w", encoding="utf-8") as f:
                f.write(corrected)
            os.replace(tmp, file_path)
            return True
        except Exception:
            return False

    def _resolve_collision(file_path, local_entry, qwen_entry):
        """
        Full collision resolution pipeline:
          1. Ask Qwen whether the two writes conflict semantically.
          2. If DIFFERENT_TOPIC or SAME_TOPIC_AGREE → no action needed.
          3. If SAME_TOPIC_CONFLICT → apply autocorrect to the file,
             log the resolution to journal.txt, notify via GUI.
        """
        verdict = _qwen_collision_check(
            file_path,
            local_entry["content_head"],
            qwen_entry["content_head"]
        )

        fname = os.path.basename(str(file_path))
        stamp = time.strftime("%Y-%m-%dT%H:%M:%S")

        if verdict.startswith("SAME_TOPIC_CONFLICT"):
            parts = verdict.split(":")
            local_term = parts[1].strip() if len(parts) > 1 else ""
            qwen_term  = parts[2].strip() if len(parts) > 2 else ""

            corrected = False
            if local_term and qwen_term and local_term != qwen_term:
                corrected = _apply_autocorrect(file_path, local_term, qwen_term)

            resolution = (
                f"\n[COLLISION_RESOLVED]\n"
                f"timestamp: {stamp}\n"
                f"file: {fname}\n"
                f"verdict: {verdict}\n"
                f"training_model_term: {local_term}\n"
                f"qwen_term: {qwen_term}\n"
                f"autocorrect_applied: {corrected}\n"
                f"rule: training model is authoritative; "
                f"qwen term shown as ({qwen_term}) if applicable\n"
                f"[/COLLISION_RESOLVED]\n"
            )
            try:
                journal = str(NOQ_DIR / "dgapi" / "datas" / "journal.txt")
                with open(journal, "a", encoding="utf-8") as f:
                    f.write(resolution)
            except Exception:
                pass

            update_gui_chat(
                "SYS",
                f"Collision resolved: {fname} | "
                f"{'✓ autocorrected' if corrected else 'logged only'} | "
                f"{local_term} ({qwen_term})"
            )
            return "resolved"

        elif verdict == "SAME_TOPIC_AGREE":
            update_gui_chat("SYS", f"Concurrent write to {fname}: same fact, no conflict.")
            return "agree"
        else:
            # DIFFERENT_TOPIC — both writes are valid, nothing to do
            return "ok"

    def scan_write_ledger_for_collisions():
        """
        Background scan called by the idle daemon.
        Finds pairs of unresolved writes to the same file from different
        sources within COLLISION_WINDOW seconds and resolves any conflicts.
        """
        with _ledger_lock:
            entries = _ledger_load()

        now = time.time()
        unresolved = [
            e for e in entries
            if not e.get("resolved") and (now - e.get("timestamp", 0)) < COLLISION_WINDOW
        ]

        # Group by file
        import collections
        by_file = collections.defaultdict(list)
        for e in unresolved:
            by_file[e["file"]].append(e)

        updated = False
        for file_path, writes in by_file.items():
            sources = {w["source"] for w in writes}
            if len(sources) < 2:
                continue  # only one engine wrote here — no potential collision

            local_writes = [w for w in writes if w["source"] == "chat_engine"]
            qwen_writes  = [w for w in writes if w["source"] == "orchestrator"]

            if not local_writes or not qwen_writes:
                continue

            # Compare most recent write from each source
            local_entry = max(local_writes, key=lambda e: e["timestamp"])
            qwen_entry  = max(qwen_writes,  key=lambda e: e["timestamp"])

            # Identical content hash → same data, skip
            if local_entry["content_hash"] == qwen_entry["content_hash"]:
                continue

            _resolve_collision(file_path, local_entry, qwen_entry)

            # Mark both as resolved
            for e in entries:
                if (e["file"] == file_path
                        and e["timestamp"] in
                        {local_entry["timestamp"], qwen_entry["timestamp"]}):
                    e["resolved"] = True
            updated = True

        if updated:
            with _ledger_lock:
                _ledger_save(entries)

    def append_semantic_memory(path, content, what=None, why=None):
        """
        Append only to an explicitly selected semantic store.
        Orchestrator does not guess destinations merely because a file exists.
        """
        spec = semantic_spec(path)
        role = spec.get("role", "UNCLASSIFIED")
        purpose = spec.get("purpose", "explicit semantic destination")
        what = what or role
        why = why or purpose

        Path(path).parent.mkdir(parents=True, exist_ok=True)
        with open(path, "a", encoding="utf-8") as f:
            f.write(content)

        note_memory_io("store", path, what, why)
        update_local_weight_ledger(path, content, multiplier=1.0, reason=what)
        publish_semantic_io_to_gui("ORCHESTRATOR MEMORY STORE")
        # Log this write so the collision detector can compare it against
        # concurrent writes from the chat engine.
        log_write_to_ledger(path, content, source="orchestrator")

        if os.path.basename(str(path)).lower() == os.path.basename(TRASH_XTX).lower():
            trash_wake_requested.set()
            update_gui_chat("SYS", "Orchestrator trash route -> WAKE recycle requested")

    # One computation = one user prompt processed through a chat engine's
    # terminal front end. The orchestrator only reads this clock; the engines
    # advance it. Age in computations is stable where dates are not.
    COMPUTATION_COUNTER_PATH = NOQ_DIR / "dgapi" / "system" / "computations.txt"

    def _computation_now():
        try:
            for line in COMPUTATION_COUNTER_PATH.read_text(encoding="utf-8", errors="ignore").splitlines():
                line = line.strip()
                if line and not line.startswith("#"):
                    return int(float(line.split()[0]))
        except Exception:
            pass
        return 0

    def orchestrator_age_in_computations(filename, key=None):
        ledger = load_local_weight_ledger()
        k = filename if key is None else f"{filename}::{key}"
        born = ledger.get("@born", {}).get(k)
        return None if born is None else max(0, _computation_now() - int(born))

    def orchestrator_computations_since_access(filename, key=None):
        ledger = load_local_weight_ledger()
        k = filename if key is None else f"{filename}::{key}"
        seen = ledger.get("@seen", {}).get(k)
        return None if seen is None else max(0, _computation_now() - int(seen))

    def load_local_weight_ledger():
        """
        Parse AItech's localized semantic token-importance ledger.
        Values are organizational weights per named memory file, not neural weights.
        """
        ledger = {}
        current = None

        if not MEMORY_WEIGHTS_PATH.exists():
            return ledger

        try:
            note_memory_io(
                "read",
                MEMORY_WEIGHTS_PATH,
                "localized semantic token-importance ledger",
                "expose per-memory-file importance to orchestrator and selected GGUF context"
            )
            with open(MEMORY_WEIGHTS_PATH, "r", encoding="utf-8", errors="ignore") as f:
                for raw in f:
                    line = raw.strip()
                    if not line or line.startswith("#"):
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
                            # State marker, not a weight. <computed> marks a
                            # sheared entry; preserve it so a save cannot drop it.
                            ledger[current][word] = value.strip()
        except Exception:
            return {}

        return ledger

    def canonical_memory_path(filename):
        virtual_names = {
            "active_context.txt", "persona.txt", "creatures.txt",
            "encyclopedia.txt", "religion.txt", "output_vocabulary.txt",
        }
        datas_names = {
            "decisions.txt", "facts.txt", "dictionary.txt", "definitions.txt",
            "thesaurus.txt", "almanac.txt", "errors.txt", "experimental.txt",
        }
        memory_names = {
            "amdream.txt", "images.txt", "audio.txt", "video.txt",
            "text_logs.txt", "weights.txt", "journal.txt",
        }
        if filename in virtual_names:
            return NOQ_DIR / "dgapi" / "virtual" / filename
        if filename in datas_names:
            return NOQ_DIR / "dgapi" / "datas" / filename
        if filename in memory_names:
            return NOQ_DIR / "data" / "memory" / filename
        return None

    def _weight_words(text):
        return re.findall(r"[A-Za-z0-9_'-]+", text.lower())

    def save_local_weight_ledger(ledger):
        tmp = str(MEMORY_WEIGHTS_PATH) + ".tmp"
        MEMORY_WEIGHTS_PATH.parent.mkdir(parents=True, exist_ok=True)
        with open(tmp, "w", encoding="utf-8") as f:
            f.write("# AItech localized semantic token-importance ledger\n")
            f.write("# Values are per named memory file, not neural-network weights.\n\n")
            for filename in sorted(ledger):
                f.write(f"[{filename}]\n")
                for word, value in sorted(
                    ledger[filename].items(),
                    key=lambda kv: (1, 0.0, kv[0]) if isinstance(kv[1], str) else (0, -float(kv[1]), kv[0])
                ):
                    if isinstance(value, str):
                        val = value          # state marker, e.g. <computed>
                    else:
                        val = str(int(value)) if float(value).is_integer() else f"{value:.4f}".rstrip("0").rstrip(".")
                    f.write(f"{word}\t{val}\n")
                f.write("\n")
        os.replace(tmp, MEMORY_WEIGHTS_PATH)

    def update_local_weight_ledger(path_or_name, content, multiplier=1.0, reason="orchestrator memory operation"):
        filename = os.path.basename(str(path_or_name))
        if filename == MEMORY_WEIGHTS_PATH.name:
            return
        words = _weight_words(content)
        if not words:
            return
        ledger = load_local_weight_ledger()
        section = ledger.setdefault(filename, {})
        for word in words:
            section[word] = section.get(word, 0.0) + float(multiplier)
        # Computation-based aging shares the ledger with token importance.
        # See the base engine for the section contract; the orchestrator writes
        # the same shapes so all three processes read one history.
        _now = _computation_now()
        _meta = ledger.setdefault("@computations", {})
        _meta["now"] = float(_now)
        _meta.setdefault("genesis", float(int(time.time())))
        _born = ledger.setdefault("@born", {})
        _seen = ledger.setdefault("@seen", {})
        _uses = ledger.setdefault("@uses", {})
        _dates = ledger.setdefault("@borndate", {})
        _modifies = float(multiplier) >= 1.0
        for _k in [filename] + [f"{filename}::{w}" for w in words]:
            if _k not in _born:
                _born[_k] = float(_now)
                if _k == filename:
                    _dates[_k] = float(int(time.time()))
            elif _modifies and _dates.get(_k) == "<computed>":
                # Regrow a sheared entry that a modifying computation touched.
                _dates[_k] = float(int(time.time()))
                _born[_k] = float(_now)
            _seen[_k] = float(_now)
            _uses[_k] = _uses.get(_k, 0.0) + 1.0
        save_local_weight_ledger(ledger)
        note_memory_io("store", MEMORY_WEIGHTS_PATH, f"token importance for {filename}", f"trace importance during {reason}")

    def publish_semantic_io_to_gui(status="ORCHESTRATOR"):
        textart = NOQ_DIR / "textart.txt"
        try:
            content = (
                "[VIEW:commands] ORCHESTRATOR\n"
                f"Active GGUF: {ACTIVE_GGUF_NAME}\n"
                f"KoboldCpp: {KOBOLDCPP_URL or 'not connected'}\n"
                f"SillyTavern: {SILLYTAVERN_URL or 'not connected'}\n"
                f"Direct GGUF mode: {'ON' if DIRECT_GGUF_MODE else 'OFF'}\n"
                "[/VIEW]\n"
                "[VIEW:stats] STATS\n"
                f"System: {status}\n"
                f"READING: {last_memory_read}\n"
                f"STORING: {last_memory_store}\n"
                "[/VIEW]\n"
                "[PROGRESS:0] ORCHESTRATOR\n"
            )
            with open(textart, "w", encoding="utf-8") as f:
                f.write(content)
        except Exception:
            pass

    def koboldcpp_generate(prompt, max_length=256, temperature=0.7):
        if not KOBOLDCPP_URL:
            raise RuntimeError("KoboldCpp daemon is not connected.")
        payload = json.dumps({
            "prompt": prompt,
            "max_context_length": 8192,
            "max_length": max_length,
            "temperature": temperature,
            "top_p": 0.9,
            "top_k": 100,
            "rep_pen": 1.1,
            "quiet": True,
        }).encode("utf-8")
        req = urllib.request.Request(
            KOBOLDCPP_URL + "/api/v1/generate",
            data=payload,
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        with urllib.request.urlopen(req, timeout=600) as response:
            body = json.loads(response.read().decode("utf-8"))
        return body["results"][0]["text"]

    def semantic_memory_context_for_prompt(prompt, max_chars=18000):
        """
        Retrieve schema-guided memory context for orchestrator agents.

        This does not dump every memory file into the prompt. It uses prompt
        keywords, file semantics, and localized weights to surface relevant stores.
        """
        if not semantic_memory_enabled or not MEMORY_SEMANTICS:
            return ""

        keywords = [
            w.lower()
            for w in re.findall(r"\b[a-zA-Z0-9_-]{2,}\b", prompt)
        ]
        weight_ledger = load_local_weight_ledger()
        scored = []

        memory_root = NOQ_DIR / "data" / "memory"
        datas_root = NOQ_DIR / "dgapi" / "datas"
        virtual_root = NOQ_DIR / "dgapi" / "virtual"

        roots = [memory_root, datas_root, virtual_root]

        for filename, spec in MEMORY_SEMANTICS.items():
            candidate = None
            for root in roots:
                p = root / filename
                if p.exists():
                    candidate = p
                    break

            if candidate is None:
                continue

            haystack = (
                filename + " "
                + spec.get("role", "") + " "
                + spec.get("purpose", "") + " "
                + spec.get("accepts", "")
            ).lower()

            score = sum(2 for kw in keywords if kw in haystack)

            local_weights = weight_ledger.get(filename, {})
            score += sum(local_weights.get(kw, 0.0) for kw in keywords)

            if score > 0:
                scored.append((score, candidate, spec))

        scored.sort(key=lambda x: x[0], reverse=True)

        chunks = []
        used = 0

        for score, path, spec in scored:
            try:
                content = read_semantic_memory(
                    path,
                    what=f"{spec.get('role','memory')} context",
                    why=f"prompt relevance score={score:.2f}"
                ).strip()
            except Exception as e:
                # Explicit error logging instead of a silent drop
                print(f"[!] Warning: Failed to ingest {path.name} - {e}")
                continue

            if not content:
                continue

            block = (
                f"\n[SEMANTIC MEMORY: {path.name} | ROLE={spec.get('role','UNKNOWN')}]\n"
                f"PURPOSE={spec.get('purpose','')}\n"
                f"{content[:5000]}\n"
                f"[/SEMANTIC MEMORY]\n"
            )

            if used + len(block) > max_chars:
                break

            chunks.append(block)
            used += len(block)

        return "".join(chunks)

    def build_semantic_reclassification_note(source_name, destination_name, content, reason):
        """
        Build a provenance-preserving reclassification record. Orchestrator can
        propose these to agents/selected GGUFs without silently deleting source data.
        """
        return (
            "[RECLASSIFIED_MEMORY]\n"
            f"timestamp: {time.strftime('%Y-%m-%dT%H:%M:%S')}\n"
            f"source: {source_name}\n"
            f"destination: {destination_name}\n"
            f"reason: {reason}\n"
            f"content: {content}\n"
            "[/RECLASSIFIED_MEMORY]\n"
        )

# -------------------------------------------------------------------------
# PINNED HEADER UI & TERMINAL CONTROL
# -------------------------------------------------------------------------
# Layout contract:
#   Row 1          : status header  (never scrolls)
#   Rows 2..N-1    : scroll region  (chat output lives here)
#   Row N          : input prompt   (never scrolls)
#
# ANSI sequences used:
#   [top;botR  : set scroll region to rows top..bot
#   [R;1H      : move cursor to row R, column 1
#   [K         : erase to end of line
#   [s / [u: save / restore cursor position

    def _term_size():
        """Return (columns, rows) of the current terminal."""
        s = shutil.get_terminal_size((80, 24))
        return s.columns, s.lines

    def _scroll_bot():
        """Last row of the scroll region (second-to-last terminal row)."""
        _, rows = _term_size()
        return max(3, rows - 1)

    def _set_scroll_region():
        """
        Restrict terminal scrolling to rows 2..(N-1).
        Row 1 holds the header; row N holds the prompt.
        Any text printed while the cursor is inside this region scrolls
        upward within it without touching the header or prompt.
        """
        sys.stdout.write(f"\033[2;{_scroll_bot()}r")

    def _draw_prompt_pin(partial=""):
        """
        Redraw the prompt line at the last terminal row without disturbing
        the cursor position in the scroll region.
        Called after every draw_pinned_header() and after processing each
        user command so the prompt remains visible.
        """
        _, rows = _term_size()
        sys.stdout.write(
            f"\033[s"            # save cursor
            f"\033[{rows};1H"   # jump to last row
            "\033[K"            # erase line
            "\033[1;32m[AIDev] > \033[0m"
            f"{partial}"
            "\033[u"            # restore cursor to wherever it was
        )
        sys.stdout.flush()

    def _move_to_scroll():
        """
        Place the cursor at the last line of the scroll region so subsequent
        print() output enters the scroll area (not the prompt row).
        Call this after input() returns and before printing any response.
        """
        sys.stdout.write(f"\033[{_scroll_bot()};1H")
        sys.stdout.flush()

    class _ScrollRegionWriter:
        """
        Thin stdout wrapper that routes every write() into the scroll region.

        Before writing it saves the cursor, moves to the last scroll line,
        writes the text, then restores the cursor. Row N is outside the terminal
        scroll region, so the live input line does not need to be redrawn here.
        In particular, never clear/repaint that row from asynchronous output:
        input()/readline may own a partially typed command there. This ensures
        daemon ticks, response rendering and processing output can continue
        scrolling without destroying what the user is visibly typing.

        ui_lock is held externally by callers when needed; this wrapper does
        not acquire it to avoid deadlocks with draw_pinned_header().
        """
        def __init__(self, underlying):
            self._u = underlying

        def write(self, text):
            if not text:
                return
            sb = _scroll_bot()
            self._u.write(
                f"\033[s"          # save the live cursor, including while user is typing
                f"\033[{sb};1H"   # last scroll line; output remains inside scroll region
                + text +
                "\033[u"          # restore exact typing/output cursor; do not touch prompt row
            )

        def flush(self):
            self._u.flush()

        def fileno(self):
            return self._u.fileno()

        @property
        def encoding(self):
            return getattr(self._u, "encoding", "utf-8")

        @property
        def errors(self):
            return getattr(self._u, "errors", "replace")

        @property
        def softspace(self):
            return getattr(self._u, "softspace", 0)

    def draw_pinned_header():
        global header_expanded, daemon_status, fg_tokens_total, bg_tokens_total, ui_paused
        if ui_paused or check_cpu_clutch(): return 

        term_width = shutil.get_terminal_size((80, 24)).columns
        active_str = " | ".join(active_cloud_models.keys()) if active_cloud_models else "Local Only"
        
        cpu_str = f"CPU:{psutil.cpu_percent()}%" if PSUTIL else ""
        left_str_raw = f"⚡ [AIDev] Active: {active_str} | GGUF:{ACTIVE_GGUF_NAME} | KCPP:{'ON' if KOBOLDCPP_URL else 'OFF'} | ST:{'ON' if SILLYTAVERN_URL else 'OFF'} {cpu_str}"
        right_str_raw = f"Daemon: {daemon_status} | FG Tok: {fg_tokens_total} | BG Tok: {bg_tokens_total} "
        
        padding = max(1, term_width - len(left_str_raw) - len(right_str_raw) - 2)
        
        sb  = _scroll_bot()
        _, rows = _term_size()
        # expanded header takes more rows; clamp scroll region accordingly
        exp_rows = min(10, rows - 3)

        with ui_lock:
            sys.stdout.write("\033[s")
            if not header_expanded:
                # header at row 1, scroll region rows 2..N-1
                sys.stdout.write(f"\033[2;{sb}r\033[1;1H\033[K")
                sys.stdout.write(f"\033[1;36m{left_str_raw}{' ' * padding}{right_str_raw}\033[0m")
            else:
                # expanded: rows 1..exp_rows are header, scroll below
                sys.stdout.write(f"\033[{exp_rows};{sb}r\033[1;1H\033[K"
                                 "\033[1;36m=== SYSTEM STATUS & REFERENCE MANUAL ===\033[0m\n")
                sys.stdout.write(f"\033[K[OK] Gemini, Claude, ChatGPT, Qwen Online.\n")
                sys.stdout.write(f"\033[K[OK] {right_str_raw}\n")
                sys.stdout.write(f"\033[K[MEM] Reading: {last_memory_read}\n")
                sys.stdout.write(f"\033[K[MEM] Storing: {last_memory_store}\n")
                sys.stdout.write("\033[K\033[1mCommands:\033[0m\n")
                sys.stdout.write("\033[K  - 'look at this: <path>' : Ingest file\n")
                sys.stdout.write("\033[K  - 'm', 'multi'           : Enter Multi-Line Paste Mode\n")
                sys.stdout.write("\033[K  - 'k', 'k: [dirs]'       : Peer-Review previous AI output\n")
                sys.stdout.write("\033[K  - 'go'/'stop'/'m N'       : Daemon control\n")
                sys.stdout.write("\033[K  - 'history', 'h'          : Open scrollable chat history\n")
                sys.stdout.write("\033[K  - '?', 'exit'             : [?] Show commands, [exit] Quit\n")
            # Header refresh owns header rows only. The main input loop owns row N.
            # Touching the prompt row here would erase a partially typed command
            # whenever a background HUD/header update occurs.
            sys.stdout.write("\033[u")
            sys.stdout.flush()

    def clear_and_init_ui():
        with ui_lock:
            # Full clear, set scroll region, draw header, draw prompt
            sys.stdout.write("\033[2J\033[1;1H")
            sys.stdout.flush()
        draw_pinned_header()           # draws header at row 1 + prompt at row N
        with ui_lock:
            _set_scroll_region()       # ensure scroll region is correct after clear
            _move_to_scroll()          # position cursor in scroll area for output
            sys.stdout.flush()

# -------------------------------------------------------------------------
# IPC SOCKET CLIENT TO AITECH LOCAL ROOMMATE
# -------------------------------------------------------------------------
    def roomate_ipc(command_str):
        """Sends a QUERY or CMD to the AItech interactive daemon on port 5678."""
        try:
            s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
            s.settimeout(15.0)
            s.connect((QWEN_LOCAL_IP_CFG, QWEN_LOCAL_PORT_CFG))
            s.sendall(command_str.encode('utf-8'))
            response = s.recv(4096).decode('utf-8').strip()
            s.close()
            return response
        except ConnectionRefusedError:
            return f"ERR: Roomate daemon is offline or {QWEN_LOCAL_IP_CFG}:{QWEN_LOCAL_PORT_CFG} is unreachable."
        except socket.timeout:
            return "ERR: Roomate daemon timed out."
        except Exception as e:
            return f"ERR: Roomate IPC failed: {e}"

    # -------------------------------------------------------------------------
    # EGR VALVE (ENTROPY RECYCLING)
    # -------------------------------------------------------------------------
    # Exhaust Gas Recirculation: siphons the oldest bracketed group from
    # trash.xtx, records it losslessly in the EGR ledger (converting strings
    # >= 8 chars to HEX), and removes it from the entropy sink.
    # Mirrors the same function in chat_and_display_interactivev3.py so both
    # engines drain the shared trash.xtx file cooperatively.
    def process_egr_valve():
        if not os.path.exists(TRASH_XTX) or os.path.getsize(TRASH_XTX) == 0:
            return
        try:
            with open(TRASH_XTX, "r", encoding="utf-8", errors="ignore") as f:
                raw = f.read()
            if not raw:
                return

            import re as _re
            match = _re.search(r'\[(.*?)\]', raw, _re.DOTALL)
            if match:
                inner_text = match.group(1)
                remaining  = raw[match.end():]
            else:
                inner_text = raw[0]
                remaining  = raw[1:]

            with open(TRASH_XTX, "w", encoding="utf-8") as f:
                f.write(remaining)

            if not inner_text:
                return

            # Chemically reduce large chunks to hex
            if len(inner_text) >= 8:
                inner_text = inner_text.encode("utf-8", errors="ignore").hex().upper()

            char_key = f"[{inner_text}]"
            egr_data = {}
            if os.path.exists(EGR_LEDGER_JSON):
                try:
                    with open(EGR_LEDGER_JSON, "r", encoding="utf-8") as f:
                        egr_data = json.load(f)
                except Exception:
                    pass

            egr_data[char_key] = egr_data.get(char_key, 0) + 1
            sorted_egr = {k: egr_data[k] for k in sorted(egr_data.keys())}
            with open(EGR_LEDGER_JSON, "w", encoding="utf-8") as f:
                json.dump(sorted_egr, f, indent=2)
        except Exception:
            pass

    # -------------------------------------------------------------------------
    # SWAP ARCHIVIST HELPERS
    # -------------------------------------------------------------------------
    # These mirror peek_oldest_swap_chunk / commit_swap_removal from
    # chat_and_display so the orchestrator can process the same swap.txt pager
    # without the local PyTorch engine needing to be running simultaneously.
    def _peek_oldest_swap_chunk(lines_to_read=40):
        """Reads the oldest N lines from swap.txt without deleting them."""
        if not os.path.exists(SWAP_FILE):
            return None, None
        try:
            with open(SWAP_FILE, "r", encoding="utf-8") as f:
                lines = f.readlines()
            if not lines:
                return None, None
            chunk     = lines[:lines_to_read]
            remaining = lines[lines_to_read:]
            cleaned   = (
                "".join(chunk)
                .replace("[", "").replace("] ", "").replace("]\n", " ")
                .replace("\u21b5", "\n").strip()
            )
            return (cleaned if cleaned else None), remaining
        except Exception:
            return None, None

    def _commit_swap_removal(remaining_lines):
        """Physically removes processed lines from swap.txt."""
        try:
            with open(SWAP_FILE, "w", encoding="utf-8") as f:
                f.writelines(remaining_lines)
        except Exception:
            pass

    def orchestrator_process_swap():
        """
        Lossless swap archivist using the orchestrator's Qwen access.

        Reads the oldest chunk from swap.txt, sends it to Qwen (via KoboldCpp
        if connected, otherwise via LiteLLM), parses the returned <file> tags,
        writes to the correct session.noq semantic stores, then commits the
        removal from swap.txt.

        Mirrors process_swap_with_qwen() in chat_and_display without requiring
        the local PyTorch model to be running.
        """
        if developer_flow_paused:
            return False
        oldest_data, remaining_lines = _peek_oldest_swap_chunk()
        if not oldest_data:
            return False

        with ui_lock:
            sys.stdout.write("\r\033[K[Orchestrator Archivist] Processing oldest swap chunk losslessly...\n")
            sys.stdout.flush()

        schema_str = "\n".join([
            f"- {f}: {s.get('role')} (Accepts: {s.get('accepts')})"
            for f, s in MEMORY_SEMANTICS.items()
        ])
        archivist_header = _oprompt(
            "SEMANTIC_ARCHIVIST",
            "You are the Semantic Archivist. Losslessly convert raw swap memory into semantic text files. Preserve all information."
        )
        capability_reference = orchestrator_qwen_map_reference()
        prompt = (
            f"<|im_start|>system\n{archivist_header}\n"
            + (f"<AItechCapabilityReference>\n{capability_reference}\n</AItechCapabilityReference>\n" if capability_reference else "")
            + "Available stores:\n"
            f"{schema_str}\n"
            "- trash.xtx: UNRESOLVED ENTROPY — route uncategorizable noise here. "
            "NEVER DELETE DATA.\n"
            "Example: <file path=\"session.noq/dgapi/datas/facts.txt\">fact</file>\n"
            "Encapsulate 100%% of input into <file> tags. Lossless is mandatory."
            "<|im_end|>\n"
            f"<|im_start|>user\nAnalyze this raw swap data losslessly:\n{oldest_data}"
            "<|im_end|>\n<|im_start|>assistant\n"
        )

        try:
            if KOBOLDCPP_URL and not DIRECT_GGUF_MODE:
                qwen_reply = koboldcpp_generate(prompt, max_length=QWEN_ARCHIVIST_MAX_CFG)
            else:
                res = completion(
                    model=LOCAL_MODEL,
                    messages=[{"role": "user", "content": prompt}],
                    api_base=MODEL_CONFIGS[LOCAL_MODEL]["api_base"]
                )
                qwen_reply = res.choices[0].message.content.strip()
        except Exception as exc:
            update_gui_chat("SYS", f"Swap archivist error: {exc}")
            return False

        with ui_lock:
            sys.stdout.write("\r\033[K" + terminal_autonomous(f"[Archivist -> Memory] {qwen_reply[:120]}...") + "\n")
            sys.stdout.flush()

        # Parse <file> tags and route to semantic stores
        import re as _re
        file_writes = _re.findall(
            r'<file path="([^"]+)">\s*(.*?)\s*</file>',
            qwen_reply, _re.DOTALL | _re.IGNORECASE
        )
        for file_path, file_content in file_writes:
            filename = os.path.basename(file_path.strip())
            # Route to trash.xtx if that's the target
            if filename == "trash.xtx":
                target = TRASH_XTX
            else:
                # Try each semantic root
                roots = [
                    str(NOQ_DIR / "dgapi" / "datas"),
                    str(NOQ_DIR / "dgapi" / "virtual"),
                    MEMORY_DIR,
                ]
                target = None
                for root in roots:
                    candidate = os.path.join(root, filename)
                    if os.path.exists(candidate) or filename in MEMORY_SEMANTICS:
                        target = candidate
                        break
                if target is None:
                    target = str(NOQ_DIR / "dgapi" / "datas" / filename)

            try:
                append_semantic_memory(
                    target,
                    f"\n{file_content.strip()}\n",
                    what="lossless swap archival",
                    why="swap archivist redistributing paged-out context tokens"
                )
            except Exception:
                pass

        _commit_swap_removal(remaining_lines)
        update_gui_chat("SYS", "Swap chunk archived losslessly.")
        return True

    def orchestrator_ponder():
        """
        Orchestrator-native pondering cycle.

        Generates two outputs from a base and mutated prompt (mirroring the
        chat engine's do_ponder) using KoboldCpp if connected, otherwise
        LiteLLM.  Interest score is computed from output similarity and
        published to the pinned header.

        The orchestrator does not write to amdream.txt directly — it sends
        the ponder result back to the chat engine via roomate_ipc so the
        local model can absorb it into its session history.
        """
        global bg_tokens_total, daemon_status

        capability_reference = orchestrator_qwen_map_reference()
        map_hint = (
            "\nUse the supplied AItech capability maps when interpreting this thought.\n"
            + capability_reference
            if capability_reference else ""
        )
        base_str = "What is the nature of aengloria and unified memory?" + map_hint
        mutated_str = list(base_str)
        if len(mutated_str) > 3:
            idx = random.randint(0, len(mutated_str) - 1)
            mutated_str[idx] = random.choice("abcdefghijklmnopqrstuvwxyz")
        mutated_str = "".join(mutated_str)

        try:
            if KOBOLDCPP_URL and not DIRECT_GGUF_MODE:
                b_text = koboldcpp_generate(
                    f"User: {base_str}\nAssistant:", max_length=40
                )
                m_text = koboldcpp_generate(
                    f"User: {mutated_str}\nAssistant:", max_length=40
                )
            else:
                for prompt, attr in [(base_str, "b_text"), (mutated_str, "m_text")]:
                    res = completion(
                        model=LOCAL_MODEL,
                        messages=[{"role": "user", "content": prompt}],
                        api_base=MODEL_CONFIGS[LOCAL_MODEL]["api_base"]
                    )
                    if res.usage:
                        bg_tokens_total += res.usage.total_tokens
                    if attr == "b_text":
                        b_text = res.choices[0].message.content.strip()
                    else:
                        m_text = res.choices[0].message.content.strip()
        except Exception:
            return

        import difflib as _dl
        interest = 1.0 - _dl.SequenceMatcher(None, b_text, m_text).ratio()
        clean = m_text.replace("\n", " ")
        with ui_lock:
            sys.stdout.write(
                "\r\033[K" + terminal_autonomous(
                    f"[OrchestratorPonder] {mutated_str[:20]} -> {clean[:40]} "
                    f"[Interest: {interest:.2f}]"
                ) + "\n"
            )
            sys.stdout.flush()
        update_gui_chat("SYS", f"Ponder: interest={interest:.2f}")

        # Forward ponder result to the chat engine so it can absorb it
        try:
            roomate_ipc(
                f"QUERY:Orchestrator ponder result (interest={interest:.2f}): {m_text}"
            )
        except Exception:
            pass


    # -------------------------------------------------------------------------
    # PROGRAMMER / PROG SHARED WORKSPACE
    # -------------------------------------------------------------------------
    def _oc_prog_safe(name):
        clean=re.sub(r"[^A-Za-z0-9._-]+","_",str(name or "").strip()).strip("._-")
        return clean[:81] or "project"

    def _oc_prog_paths(project):
        project=_oc_prog_safe(project)
        return {
            "source":CODE_SOURCE/project,
            "configure":CODE_CONFIGURE/project,
            "build":CODE_BUILD/project,
            "program":CODE_PROGRAM/project,
            "comments":CODE_COMMENTS/project,
        }

    def _oc_prog_prefs():
        result={}; current=None
        if not PROGRAMMER_PREFS.is_file():
            return result
        try:
            for raw in PROGRAMMER_PREFS.read_text(encoding="utf-8",errors="ignore").splitlines():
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
                        inner=val[1:-1] if val.startswith("[") and val.endswith("]") else val
                        result[current][key]=[x.strip() for x in inner.split(",") if x.strip()]
                    elif key=="qwen prompt":
                        result[current][key]=val.strip().strip('"').strip("'")
                    elif key=="active projects":
                        inner=val[1:-1] if val.startswith("{") and val.endswith("}") else val
                        result[current][key]=[x.strip() for x in inner.split(",") if x.strip()]
        except OSError:
            pass
        return result

    def _oc_prog_set_active(project,language,active=True):
        project=_oc_prog_safe(project); language=str(language or "").lower().strip()
        if not PROGRAMMER_PREFS.is_file(): return False
        lines=PROGRAMMER_PREFS.read_text(encoding="utf-8",errors="ignore").splitlines()
        inside=False
        for i,line in enumerate(lines):
            s=line.strip()
            if s.startswith("[") and s.endswith("]"):
                inside=(s[1:-1].strip().lower()==language); continue
            if inside and s.lower().startswith("active projects") and "=" in s:
                raw=s.split("=",1)[1].strip()
                inner=raw[1:-1] if raw.startswith("{") and raw.endswith("}") else raw
                projects=[x.strip() for x in inner.split(",") if x.strip()]
                if active and project not in projects: projects.append(project)
                if not active: projects=[x for x in projects if x!=project]
                lines[i]="active projects = {"+", ".join(projects)+"}"
                PROGRAMMER_PREFS.write_text("\n".join(lines)+"\n",encoding="utf-8")
                return True
        return False

    def _oc_prog_meta(project):
        for path in _oc_prog_paths(project).values():
            meta=path/"aitech_project.json"
            try:
                if meta.is_file():
                    return json.loads(meta.read_text(encoding="utf-8",errors="ignore"))
            except Exception:
                pass
        return {}

    def _oc_prog_write_meta(project,meta):
        for path in _oc_prog_paths(project).values():
            path.mkdir(parents=True,exist_ok=True)
            try: (path/"aitech_project.json").write_text(json.dumps(meta,indent=2)+"\n",encoding="utf-8")
            except OSError: pass

    def _oc_prog_ledger(project):
        project=_oc_prog_safe(project)
        path=_oc_prog_paths(project)["comments"]/"token_ledger.json"
        data={"project":project,"processed_tokens":0,"events":0,"by_activity":{},"valuation":{"token_attention_score":0.0,"interpretation":"no recorded model processing yet"}}
        try:
            if path.is_file():
                loaded=json.loads(path.read_text(encoding="utf-8",errors="ignore"))
                if isinstance(loaded,dict): data.update(loaded)
        except Exception: pass
        return data

    def _oc_prog_record_tokens(project,count,activity="orchestrator"):
        try: count=max(0,int(count))
        except Exception: count=0
        data=_oc_prog_ledger(project)
        if count<=0: return data
        data["processed_tokens"]=int(data.get("processed_tokens",0))+count
        data["events"]=int(data.get("events",0))+1
        by=dict(data.get("by_activity") or {})
        by[activity]=int(by.get(activity,0))+count
        data["by_activity"]=by
        score=round(__import__("math").log10(data["processed_tokens"]+1)*10.0 + min(data["events"],1000)*0.01,4)
        data["valuation"]={"token_attention_score":score,"interpretation":"orchestrator/model attention history; not a code-quality score"}
        data["last_update"]=time.strftime("%Y-%m-%dT%H:%M:%S")
        path=_oc_prog_paths(project)["comments"]/"token_ledger.json"
        path.parent.mkdir(parents=True,exist_ok=True)
        try: path.write_text(json.dumps(data,indent=2)+"\n",encoding="utf-8")
        except OSError: pass
        meta=_oc_prog_meta(project)
        if meta:
            meta["processed_tokens"]=data["processed_tokens"]
            meta["token_events"]=data["events"]
            meta["project_valuation"]=data["valuation"]
            _oc_prog_write_meta(project,meta)
        return data

    def _oc_prog_estimate_tokens(text):
        return max(1,(len(str(text or ""))+3)//4) if text else 0

    def _oc_prog_write_if_missing(path,content,executable=False):
        path=Path(path); path.parent.mkdir(parents=True,exist_ok=True)
        if path.exists(): return
        path.write_text(content,encoding="utf-8")
        if executable:
            try: path.chmod(0o755)
            except OSError: pass

    def _oc_prog_build_script(project,language):
        root='ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../../.." && pwd)"\n'
        host_os=sys.platform.lower()
        host_arch=(os.uname().machine.lower() if hasattr(os,"uname") else "")
        if language=="asm":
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
                    'nasm -f macho64 "$SRC" -o "$OBJ"\nclang "$OBJ" -o "$OUT"\nchmod +x "$OUT"\necho "$OUT"\n'
                )
            return "#!/usr/bin/env bash\nset -e\n"+root+(
                f'SRC="$ROOT/code/source/{project}/main.asm"\n'
                f'OBJ="$ROOT/code/build/{project}/main.o"\n'
                f'OUT="$ROOT/code/program/{project}/{project}"\n'
                'mkdir -p "$(dirname "$OBJ")" "$(dirname "$OUT")"\n'
                'nasm -f elf64 "$SRC" -o "$OBJ"\nld "$OBJ" -o "$OUT"\nchmod +x "$OUT"\necho "$OUT"\n'
            )
        if language=="c":
            return "#!/usr/bin/env bash\nset -e\n"+root+(
                f'SRC="$ROOT/code/source/{project}/main.c"\n'
                f'OBJ="$ROOT/code/build/{project}/main.o"\n'
                f'OUT="$ROOT/code/program/{project}/{project}"\n'
                'mkdir -p "$(dirname "$OBJ")" "$(dirname "$OUT")"\n'
                'cc -c "$SRC" -o "$OBJ"\ncc "$OBJ" -o "$OUT"\nchmod +x "$OUT"\necho "$OUT"\n'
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
                'jar cfm "$OUT" "$MANIFEST" -C "$CLASSDIR" .\necho "$OUT"\n'
            )
        return ""

    def _oc_prog_new(project,language):
        project=_oc_prog_safe(project); language=str(language or "").lower().strip()
        prefs=_oc_prog_prefs()
        if language not in prefs:
            return False,f"Language [{language}] is not configured in {PROGRAMMER_PREFS}."
        paths=_oc_prog_paths(project)
        for path in paths.values(): path.mkdir(parents=True,exist_ok=True)
        host_os=sys.platform.lower(); host_arch=(os.uname().machine.lower() if hasattr(os,"uname") else "")
        meta={
            "project":project,"language":language,
            "pipeline":["source","configure","build","program","comments"],
            "layout_policy":"AItech programmer/prog shared orchestrator v38",
            "programmer_prefs_layout":prefs[language],
            "created":time.strftime("%Y-%m-%dT%H:%M:%S"),
            "host_os":host_os,"host_arch":host_arch,
        }
        if language=="asm":
            if host_os=="darwin" and host_arch in ("arm64","aarch64"):
                meta["artifacts"]={"source":"main.s","configure":"build.sh","build":"main.o","program":project}
                meta["asm_toolchain"]="clang arm64 assembler/linker"
                _oc_prog_write_if_missing(paths["source"]/"main.s",".text\n.globl _main\n.p2align 2\n_main:\n    mov w0, #0\n    ret\n")
            else:
                meta["artifacts"]={"source":"main.asm","configure":"build.sh","build":"main.o","program":project}
                meta["asm_toolchain"]="NASM + linker"
                _oc_prog_write_if_missing(paths["source"]/"main.asm","global _start\nsection .text\n_start:\n    mov rax, 60\n    xor rdi, rdi\n    syscall\n")
            _oc_prog_write_if_missing(paths["configure"]/"build.sh",_oc_prog_build_script(project,language),True)
        elif language=="c":
            meta["artifacts"]={"source":"main.c","configure":"build.sh","build":"main.o","program":project}
            _oc_prog_write_if_missing(paths["source"]/"main.c",'#include <stdio.h>\nint main(void){ puts("AItech programmer project"); return 0; }\n')
            _oc_prog_write_if_missing(paths["configure"]/"build.sh",_oc_prog_build_script(project,language),True)
        elif language=="java":
            meta["artifacts"]={"build":"Main.java","source":"Main.class","configure":"build.sh + dependencies.txt","program":project+".jar"}
            _oc_prog_write_if_missing(paths["build"]/"Main.java",'public class Main { public static void main(String[] args) { System.out.println("AItech programmer project"); } }\n')
            _oc_prog_write_if_missing(paths["configure"]/"dependencies.txt","Prerequisites: JDK with javac and jar on PATH.\n")
            _oc_prog_write_if_missing(paths["configure"]/"build.sh",_oc_prog_build_script(project,language),True)
        elif language=="bash":
            meta["artifacts"]={"program":project+".sh","configure":"dependencies.txt"}
            _oc_prog_write_if_missing(paths["program"]/(project+".sh"),'#!/usr/bin/env bash\necho "AItech programmer project"\n',True)
            _oc_prog_write_if_missing(paths["configure"]/"dependencies.txt","Bash directly runnable program.\n")
        elif language=="python":
            meta["artifacts"]={"program":project+".py","configure":"requirements.txt"}
            _oc_prog_write_if_missing(paths["program"]/(project+".py"),'#!/usr/bin/env python3\nprint("AItech programmer project")\n',True)
            _oc_prog_write_if_missing(paths["configure"]/"requirements.txt","")
        else:
            _oc_prog_write_if_missing(paths["configure"]/"README.txt",f"Language {language} is controlled by programmer.prefs. Define build/link steps for this project here.\n")
        _oc_prog_write_meta(project,meta)
        readme=paths["comments"]/"README.txt"
        _oc_prog_write_if_missing(readme,"Shared PROG context memory. Keep restoration/rationale/snippet notes here by referenced file type.\n")
        _oc_prog_record_tokens(project,1,"project_creation")
        _oc_prog_set_active(project,language,True)
        return True,paths

    def _oc_prog_session_path(project):
        return _oc_prog_paths(project)["comments"]/"project_session.json"

    def _oc_prog_latest_file(project):
        latest=None; latest_mt=0.0
        for stage,path in _oc_prog_paths(project).items():
            if not path.is_dir(): continue
            for candidate in path.rglob("*"):
                if not candidate.is_file() or candidate.name in ("aitech_project.json","token_ledger.json","project_session.json"):
                    continue
                try: mt=candidate.stat().st_mtime
                except OSError: continue
                if mt>latest_mt:
                    latest_mt=mt; latest=candidate
        if latest is None: return "",""
        try: rel=str(latest.relative_to(CODE_ROOT))
        except Exception: rel=str(latest)
        return rel,time.strftime("%Y-%m-%d %H:%M:%S",time.localtime(latest_mt))

    def _oc_prog_session(project):
        project=_oc_prog_safe(project); meta=_oc_prog_meta(project)
        data={"project":project,"language":meta.get("language",""),"status":"stopped","last_operation":"none","last_error":"","progress":0,"progress_label":"IDLE","last_updated_file":"","last_updated_time":""}
        try:
            path=_oc_prog_session_path(project)
            if path.is_file():
                loaded=json.loads(path.read_text(encoding="utf-8",errors="ignore"))
                if isinstance(loaded,dict): data.update(loaded)
        except Exception: pass
        return data

    def _oc_prog_session_update(project,**changes):
        project=_oc_prog_safe(project); data=_oc_prog_session(project)
        data.update(changes); data["updated_at"]=time.strftime("%Y-%m-%dT%H:%M:%S")
        meta=_oc_prog_meta(project)
        if meta: data["language"]=meta.get("language",data.get("language",""))
        lf,lt=_oc_prog_latest_file(project)
        if lf:
            data["last_updated_file"]=lf; data["last_updated_time"]=lt
        path=_oc_prog_session_path(project); path.parent.mkdir(parents=True,exist_ok=True)
        try: path.write_text(json.dumps(data,indent=2)+"\n",encoding="utf-8")
        except OSError: pass
        return data

    def _oc_prog_open(project):
        return _oc_prog_session(project).get("status")=="running"

    def _oc_prog_gui(project,progress,label,output="",error=""):
        project=_oc_prog_safe(project)
        state=_oc_prog_session_update(project,progress=int(progress),progress_label=str(label),last_error=(str(error) if error else _oc_prog_session(project).get("last_error","")))
        meta=_oc_prog_meta(project); ledger=_oc_prog_ledger(project)
        asciiart=NOQ_DIR/"asciiart.txt"; textart=NOQ_DIR/"textart.txt"
        lines=(str(output).splitlines()[-6:] if output else [
            f"PROG {project} [{meta.get('language','')}] {state.get('status','')}",
            f"{label} {int(progress)}%",
            f"Last: {state.get('last_updated_file') or '(none)'}",
            f"Time: {state.get('last_updated_time') or '(none)'}",
            f"Error: {(state.get('last_error') or 'none')[:120]}",
        ])
        try: asciiart.write_text("\n".join("[PROG] "+x if output else x for x in lines)+"\n",encoding="utf-8")
        except OSError: pass
        try:
            textart.write_text(
                "[VIEW:project] PROGRAMMER PROJECT\n"
                f"Project: {project} | Language: {meta.get('language','')} | Session: {state.get('status','')}\n"
                f"Source: {_oc_prog_paths(project)['source']}\n"
                f"Configure: {_oc_prog_paths(project)['configure']}\n"
                f"Build: {_oc_prog_paths(project)['build']}\n"
                f"Program: {_oc_prog_paths(project)['program']}\n"
                f"Comments: {_oc_prog_paths(project)['comments']}\n"
                f"Last updated: {state.get('last_updated_file') or '(none)'} @ {state.get('last_updated_time') or '(none)'}\n"
                f"Last operation: {state.get('last_operation','none')}\n"
                f"Last error: {state.get('last_error') or 'none'}\n"
                f"Processed tokens: {ledger.get('processed_tokens',0)} | Value: {ledger.get('valuation',{}).get('token_attention_score',0)}\n"
                "[/VIEW]\n"
                f"[PROGRESS:{int(progress)}] {label}\n",
                encoding="utf-8"
            )
        except OSError: pass

    def _oc_prog_start(project,resume=False):
        global programmer_mode_enabled, active_programmer_project
        project=_oc_prog_safe(project); meta=_oc_prog_meta(project)
        if not meta: return False,f"No project metadata found for {project}."
        prev=_oc_prog_session(project)
        state=_oc_prog_session_update(project,status="running",opened_at=(prev.get("opened_at") or time.strftime("%Y-%m-%dT%H:%M:%S")),last_operation=("resume" if resume else "start"),last_error="",progress=0,progress_label=("RESUMED" if resume else "STARTED"))
        active_programmer_project=project; programmer_mode_enabled=True
        _oc_prog_set_active(project,meta.get("language"),True)
        _oc_prog_gui(project,0,state["progress_label"])
        return True,state

    def _oc_prog_pause(project):
        global programmer_mode_enabled, active_programmer_project
        project=_oc_prog_safe(project)
        if not _oc_prog_meta(project): return False,f"No project metadata found for {project}."
        state=_oc_prog_session_update(project,status="paused",last_operation="pause",progress=0,progress_label="PAUSED")
        active_programmer_project=project; programmer_mode_enabled=True
        _oc_prog_gui(project,0,"PAUSED")
        return True,state

    def _oc_prog_stop(project):
        global programmer_mode_enabled, active_programmer_project
        project=_oc_prog_safe(project)
        if not _oc_prog_meta(project): return False,f"No project metadata found for {project}."
        state=_oc_prog_session_update(project,status="stopped",last_operation="stop",progress=0,progress_label="STOPPED")
        _oc_prog_set_active(project,_oc_prog_meta(project).get("language"),False)
        if active_programmer_project==project: active_programmer_project=None
        programmer_mode_enabled=False
        _oc_prog_gui(project,0,"STOPPED")
        return True,state

    def _oc_prog_language_prompt(project):
        meta=_oc_prog_meta(project); lang=str(meta.get("language","")).lower()
        layout=_oc_prog_prefs().get(lang,{})
        return str(layout.get("qwen prompt") or f"You are the coding engine for a {lang} project. Generate only {lang}-appropriate artifacts in the declared AItech stage paths.")

    def _oc_prog_generation_context(project,request):
        project=_oc_prog_safe(project); meta=_oc_prog_meta(project); lang=str(meta.get("language","")).lower()
        layout=_oc_prog_prefs().get(lang,{})
        paths=_oc_prog_paths(project)
        comments=[]
        for f in sorted(paths["comments"].glob("*.comments.txt")):
            try: comments.append(f"\n--- {f.name} ---\n"+f.read_text(encoding="utf-8",errors="ignore")[:3000])
            except OSError: pass
        return f"""<AItechProgrammerProject>
PROJECT={project}
LANGUAGE={lang}
HOST_OS={meta.get('host_os',sys.platform)}
HOST_ARCH={meta.get('host_arch',(os.uname().machine if hasattr(os,'uname') else 'unknown'))}
TOOLCHAIN={meta.get('asm_toolchain','language default')}
SESSION_STATUS={_oc_prog_session(project).get('status')}
SOURCE={paths['source']}
CONFIGURE={paths['configure']}
BUILD={paths['build']}
PROGRAM={paths['program']}
COMMENTS={paths['comments']}
LAYOUT={layout}
LANGUAGE_QWEN_PROMPT={_oc_prog_language_prompt(project)}
HARD CONTRACT:
- This request concerns only PROJECT={project} and LANGUAGE={lang}.
- Never silently substitute Python or any other language for {lang}.
- Return editable files only with <progfile stage="source|configure|build|program|comments" path="relative_filename">CONTENT</progfile>.
- Never use absolute paths or .. and never write outside this project's five folders.
- Respect programmer.prefs stage/file-type placement.
- Build artifacts should be produced by the build pipeline, not fabricated as text.
PROJECT COMMENTS:
{''.join(comments)[:8000]}
</AItechProgrammerProject>
<DeveloperRequest>{request}<${DEV_KERNEL}eloperRequest>"""

    def _oc_prog_allowed(stage,name,layout):
        allowed=layout.get(stage,[]) or []
        if not allowed: return stage=="comments"
        for item in allowed:
            item=str(item)
            if item.startswith(".") and name.lower().endswith(item.lower()): return True
            if name==item: return True
            if item.lower() in ("binary","executable") and "." not in name: return True
        return stage=="configure" and name.endswith((".sh",".txt",".md",".json",".toml",".mk",".cmake",".mf",".env"))

    def _oc_prog_candidate_path(project):
        return _oc_prog_paths(project)["comments"]/"pending_generation.json"

    def _oc_prog_save_candidate(project,response,request="",status="pending",source="generation"):
        project=_oc_prog_safe(project)
        data={
            "project":project,
            "language":_oc_prog_meta(project).get("language",""),
            "response":str(response or ""),
            "request":str(request or ""),
            "status":status,
            "source":source,
            "updated_at":time.strftime("%Y-%m-%dT%H:%M:%S"),
        }
        path=_oc_prog_candidate_path(project); path.parent.mkdir(parents=True,exist_ok=True)
        try: path.write_text(json.dumps(data,indent=2)+"\n",encoding="utf-8")
        except OSError: pass
        return data

    def _oc_prog_load_candidate(project):
        try:
            path=_oc_prog_candidate_path(project)
            if path.is_file():
                data=json.loads(path.read_text(encoding="utf-8",errors="ignore"))
                if isinstance(data,dict): return data
        except Exception: pass
        return {}

    def _oc_prog_primary_target(project):
        project=_oc_prog_safe(project); meta=_oc_prog_meta(project); lang=str(meta.get("language","")).lower(); art=meta.get("artifacts") or {}
        if lang=="asm": return "source",str(art.get("source") or ("main.s" if meta.get("host_os")=="darwin" and meta.get("host_arch") in ("arm64","aarch64") else "main.asm"))
        if lang=="c": return "source",str(art.get("source") or "main.c")
        if lang=="java": return "build",str(art.get("build") or "Main.java")
        if lang=="bash": return "program",str(art.get("program") or (project+".sh"))
        if lang=="python": return "program",str(art.get("program") or (project+".py"))
        layout=_oc_prog_prefs().get(lang,{})
        for stage in ("source","build","program"):
            for item in layout.get(stage,[]) or []:
                if str(item).startswith("."): return stage,"main"+str(item)
        return "source","main.txt"

    def _oc_prog_candidate_code(text):
        raw=str(text or "").strip()
        fenced=re.findall(r"```(?:[A-Za-z0-9_+.-]+)?\s*\n(.*?)```",raw,re.S)
        if fenced: return max(fenced,key=len).strip()
        return raw

    def _oc_prog_existing_files(project):
        project=_oc_prog_safe(project); lang=str(_oc_prog_meta(project).get("language","")).lower(); layout=_oc_prog_prefs().get(lang,{})
        found=[]; ignored={"aitech_project.json","token_ledger.json","project_session.json","pending_generation.json","README.txt"}
        for stage,path in _oc_prog_paths(project).items():
            if not path.is_dir(): continue
            for fp in sorted(path.rglob("*")):
                if fp.is_file() and fp.name not in ignored and _oc_prog_allowed(stage,fp.name,layout):
                    try: rel=str(fp.relative_to(path))
                    except Exception: rel=fp.name
                    found.append((stage,rel))
        return found

    def _oc_prog_candidate_target(project,candidate):
        response=str(candidate.get("response","") or "")
        records=re.findall(r'<progfile\s+stage="([^"]+)"\s+path="([^"]+)">(.*?)</progfile>',response,re.S|re.I)
        if records:
            stage,rel,_=records[0]
            return stage.strip().lower(),rel.strip().replace("\\","/"),False
        if str(candidate.get("source","")).lower()=="rewrite":
            stage,rel=_oc_prog_primary_target(project)
            return stage,rel,False
        request=str(candidate.get("request","") or "").lower()
        matches=[]
        for stage,rel in _oc_prog_existing_files(project):
            if Path(rel).name.lower() in request or rel.lower() in request:
                matches.append((stage,rel))
        if len(matches)==1:
            return matches[0][0],matches[0][1],False
        if any(word in request for word in ("modify","update","fix","debug","repair","change","edit","refactor","rewrite")):
            stage,rel=_oc_prog_primary_target(project)
            if (_oc_prog_paths(project)[stage]/rel).is_file():
                return stage,rel,False
        return None,None,True

    def _oc_prog_stage_for_filename(project,filename):
        filename=Path(str(filename or "").strip()).name
        if not filename: return None,"Filename is empty."
        if filename in (".","..") or "/" in filename or "\\" in filename:
            return None,"Use a filename only, not a path."
        lang=str(_oc_prog_meta(project).get("language","")).lower(); layout=_oc_prog_prefs().get(lang,{})
        matches=[stage for stage in ("source","configure","build","program","comments") if _oc_prog_allowed(stage,filename,layout)]
        preferred=[s for s in ("source","build","program") if s in matches]
        if len(preferred)==1: return preferred[0],None
        if len(matches)==1: return matches[0],None
        if not matches: return None,f"Filename {filename} does not match [{lang}] programmer.prefs."
        return None,f"Filename {filename} is ambiguous across stages: {', '.join(matches)}."

    def _oc_prog_inject_wrapper(stage,rel,response):
        body=_oc_prog_candidate_code(response)
        if not body: return ""
        return f'<progfile stage="{stage}" path="{rel}">\n{body.rstrip()}\n</progfile>'

    def _oc_prog_write_candidate(project,filename=None):
        project=_oc_prog_safe(project)
        if not _oc_prog_open(project): return False,f"Project {project} is not running. Use prog resume {project}."
        candidate=_oc_prog_load_candidate(project)
        response=str(candidate.get("response","") or "")
        if not response: return False,"No pending generation candidate exists."

        stage,rel,needs_filename=_oc_prog_candidate_target(project,candidate)
        if needs_filename:
            if not filename:
                return False,{
                    "need_filename":True,
                    "message":"Pending candidate is an unnamed new file. Enter the filename to commit it.",
                    "language":_oc_prog_meta(project).get("language",""),
                    "layout":_oc_prog_prefs().get(str(_oc_prog_meta(project).get("language","")).lower(),{}),
                }
            rel=Path(str(filename).strip()).name
            stage,error=_oc_prog_stage_for_filename(project,rel)
            if error: return False,error

        lang=str(_oc_prog_meta(project).get("language","")).lower(); layout=_oc_prog_prefs().get(lang,{})
        if stage not in ("source","configure","build","program","comments"):
            return False,f"Unknown project stage: {stage}"
        if rel.startswith("/") or ".." in Path(rel).parts:
            return False,f"Unsafe project filename/path: {rel}"
        if not _oc_prog_allowed(stage,Path(rel).name,layout):
            return False,f"{stage}/{rel} conflicts with programmer.prefs."

        records=re.findall(r'<progfile\s+stage="([^"]+)"\s+path="([^"]+)">(.*?)</progfile>',response,re.S|re.I)
        if records:
            wrapped=response
        else:
            wrapped=_oc_prog_inject_wrapper(stage,rel,response)
            if not wrapped: return False,"Pending candidate contains no writable code."
            candidate["response"]=wrapped
            candidate["wrapper_injected"]=True
            candidate["wrapper_injected_at"]=time.strftime("%Y-%m-%dT%H:%M:%S")
            candidate["resolved_stage"]=stage
            candidate["resolved_filename"]=rel
            try: _oc_prog_candidate_path(project).write_text(json.dumps(candidate,indent=2)+"\n",encoding="utf-8")
            except OSError: pass

        _oc_prog_gui(project,25,f"VALIDATING WRITE {stage}/{rel}")
        ok,details=_oc_prog_apply_generation(project,wrapped)
        if not ok: return False,"; ".join(str(x) for x in details)

        candidate=_oc_prog_load_candidate(project) or candidate
        candidate["status"]="written"
        candidate["written_to"]=f"{stage}/{project}/{rel}"
        candidate["written_at"]=time.strftime("%Y-%m-%dT%H:%M:%S")
        try: _oc_prog_candidate_path(project).write_text(json.dumps(candidate,indent=2)+"\n",encoding="utf-8")
        except OSError: pass
        _oc_prog_session_update(project,last_operation="candidate write",last_error="",progress=100,progress_label="WRITE COMPLETE")
        _oc_prog_gui(project,100,"WRITE COMPLETE",output=f"Wrote candidate -> {candidate['written_to']}")
        return True,candidate["written_to"]

    def _oc_prog_file_context(project,max_chars=18000):
        chunks=[]; used=0; ignored={"aitech_project.json","token_ledger.json","project_session.json","pending_generation.json"}
        for stage,path in _oc_prog_paths(project).items():
            if not path.is_dir(): continue
            for fp in sorted(path.rglob("*")):
                if not fp.is_file() or fp.name in ignored: continue
                try: body=fp.read_text(encoding="utf-8",errors="ignore")
                except Exception: continue
                try: rel=str(fp.relative_to(CODE_ROOT))
                except Exception: rel=str(fp)
                block=f"\n--- EXISTING {rel} ---\n{body}\n"
                if used+len(block)>max_chars:
                    return "".join(chunks)+(block[:max(0,max_chars-used)] if max_chars-used>200 else "")
                chunks.append(block); used+=len(block)
        return "".join(chunks)

    def _oc_prog_rewrite_candidate(project,instructions):
        project=_oc_prog_safe(project)
        if not _oc_prog_open(project): return False,f"Project {project} is not running. Use prog resume {project}."
        cand=_oc_prog_load_candidate(project); previous=str(cand.get("response","") or "")
        if not previous: return False,"No previous generated candidate exists to rewrite."
        instructions=str(instructions or "").strip()
        if not instructions: return False,"Usage: rewrite <instructions>"
        meta=_oc_prog_meta(project); lang=meta.get("language","")
        prompt=f"""<AItechProgrammerRewrite>
PROJECT={project}
LANGUAGE={lang}
LANGUAGE_QWEN_PROMPT={_oc_prog_language_prompt(project)}
PRIMARY_TARGET={_oc_prog_primary_target(project)}
Compare the previous candidate with the live project files. Apply the developer's rewrite instructions while preserving the project's language, architecture/toolchain, folder conventions, and intended behavior.
Return ONLY the complete revised candidate source text for the primary editable artifact. Do not use markdown fences or <progfile> tags.
<PreviousCandidate>
{previous}
</PreviousCandidate>
<ProjectFiles>
{_oc_prog_file_context(project)}
</ProjectFiles>
<RewriteInstructions>
{instructions}
</RewriteInstructions>
</AItechProgrammerRewrite>"""
        _oc_prog_session_update(project,last_operation="rewrite",last_error="",progress=10,progress_label="REWRITE START")
        _oc_prog_gui(project,10,"REWRITE START")
        _oc_prog_record_tokens(project,_oc_prog_estimate_tokens(instructions),"rewrite_instruction")
        output=execute_prompt(prompt,programmer_project=None,capture_only=True)
        if not output:
            msg="Rewrite model returned no candidate."
            _oc_prog_gui(project,0,"REWRITE FAILED",output=msg,error=msg); return False,msg
        _oc_prog_save_candidate(project,output,request=instructions,status="pending",source="rewrite")
        _oc_prog_record_tokens(project,_oc_prog_estimate_tokens(output),"rewrite_output")
        _oc_prog_session_update(project,last_operation="rewrite",last_error="",progress=100,progress_label="REWRITE CANDIDATE READY")
        _oc_prog_gui(project,100,"REWRITE CANDIDATE READY",output=output)
        return True,output

    def _oc_prog_apply_generation(project,response):
        project=_oc_prog_safe(project); meta=_oc_prog_meta(project); lang=str(meta.get("language","")).lower(); layout=_oc_prog_prefs().get(lang,{})
        records=re.findall(r'<progfile\s+stage="([^"]+)"\s+path="([^"]+)">(.*?)</progfile>',str(response),re.S|re.I)
        if not records:
            msg="No structured <progfile> records returned; no project files changed."
            _oc_prog_session_update(project,last_operation="generation",last_error=msg,progress=0,progress_label="GENERATION FAILED")
            _oc_prog_gui(project,0,"GENERATION FAILED",output=msg,error=msg)
            return False,[msg]
        results=[]; errors=[]
        for n,(stage,rel,body) in enumerate(records,1):
            stage=stage.lower().strip(); rel=rel.strip().replace("\\","/")
            _oc_prog_gui(project,min(90,20+int(n/max(1,len(records))*65)),f"WRITING {stage}/{rel}")
            if stage not in ("source","configure","build","program","comments") or rel.startswith("/") or ".." in Path(rel).parts:
                errors.append(f"rejected unsafe stage/path {stage}/{rel}"); continue
            name=Path(rel).name
            if not _oc_prog_allowed(stage,name,layout):
                errors.append(f"rejected {stage}/{rel}: wrong file type for [{lang}]"); continue
            root=_oc_prog_paths(project)[stage].resolve(); target=(root/rel).resolve()
            if root not in target.parents and target!=root:
                errors.append(f"rejected path outside stage: {rel}"); continue
            target.parent.mkdir(parents=True,exist_ok=True)
            try:
                target.write_text(body.lstrip("\n").rstrip()+"\n",encoding="utf-8")
                results.append(str(target.relative_to(CODE_ROOT)))
            except OSError as exc: errors.append(str(exc))
        if results: _oc_prog_record_tokens(project,_oc_prog_estimate_tokens(response),"generation_output")
        err="; ".join(errors)
        _oc_prog_session_update(project,last_operation="generation",last_error=err,progress=(100 if results else 0),progress_label=("GENERATION COMPLETE" if results else "GENERATION FAILED"))
        _oc_prog_gui(project,100 if results else 0,"GENERATION COMPLETE" if results else "GENERATION FAILED",error=err)
        return bool(results),results+errors

    def _oc_prog_comment(project,filetype,note):
        project=_oc_prog_safe(project)
        if not _oc_prog_meta(project):
            return False,f"No project metadata found for {project}."
        slug=re.sub(r"[^A-Za-z0-9._+-]+","_",str(filetype or "general")).strip("._") or "general"
        path=_oc_prog_paths(project)["comments"]/(slug+".comments.txt")
        entry=(
            "=== AItech ORCHESTRATOR PROGRAMMER COMMENT ===\n"
            f"timestamp: {time.strftime('%Y-%m-%dT%H:%M:%S')}\n"
            f"project: {project}\nregarding filetype: {filetype}\n"
            f"comment: {note.strip()}\n=== END COMMENT ===\n\n"
        )
        with open(path,"a",encoding="utf-8") as f: f.write(entry)
        _oc_prog_record_tokens(project,_oc_prog_estimate_tokens(note),"comment_context")
        return True,str(path)

    def _oc_prog_resolve_source(project,filename):
        project=_oc_prog_safe(project); filename=str(filename or "").strip().strip("<>")
        if not filename: return None,None,"Filename is required."
        if Path(filename).is_absolute() or ".." in Path(filename).parts: return None,None,"Unsafe filename/path."
        matches=[]
        for stage in ("source","build"):
            root=_oc_prog_paths(project)[stage]
            target=(root/filename).resolve()
            try:
                root_resolved=root.resolve()
                if (target==root_resolved or root_resolved in target.parents) and target.is_file():
                    matches.append((stage,target))
            except Exception: pass
        if len(matches)==1: return matches[0][0],matches[0][1],None
        if len(matches)>1: return None,None,f"Filename {filename} is ambiguous across editable stages."
        return None,None,f"Project file not found: {filename}"

    def _oc_prog_names(filename):
        name=Path(str(filename or "").strip().strip("<>")).name
        return name,(Path(name).stem or name)

    def _oc_prog_compile_script(project,filename):
        _,stem=_oc_prog_names(filename)
        return _oc_prog_paths(project)["configure"]/(stem+".compile.sh")

    def _oc_prog_object(project,filename):
        _,stem=_oc_prog_names(filename); lang=str(_oc_prog_meta(project).get("language","")).lower()
        if lang=="java": return _oc_prog_paths(project)["source"]/(stem+".class")
        return _oc_prog_paths(project)["build"]/(stem+".o")

    def _oc_prog_binary(project,filename):
        name,stem=_oc_prog_names(filename); lang=str(_oc_prog_meta(project).get("language","")).lower()
        if lang=="java": return _oc_prog_paths(project)["program"]/(stem+".jar")
        if lang in ("bash","python"): return _oc_prog_paths(project)["program"]/name
        return _oc_prog_paths(project)["program"]/stem

    def _oc_prog_configure_file(project,filename):
        project=_oc_prog_safe(project)
        if not _oc_prog_open(project): return False,f"Project {project} is not running. Use prog resume {project}."
        stage,source,error=_oc_prog_resolve_source(project,filename)
        if error: return False,error
        meta=_oc_prog_meta(project); lang=str(meta.get("language","")).lower()
        obj=_oc_prog_object(project,filename); script=_oc_prog_compile_script(project,filename)
        if lang=="asm":
            host_os=str(meta.get("host_os",sys.platform)).lower(); host_arch=str(meta.get("host_arch","")).lower()
            if host_os=="darwin" and host_arch in ("arm64","aarch64"):
                command=f'clang -arch arm64 -c "{source}" -o "{obj}"'
            elif host_os=="darwin":
                command=f'nasm -f macho64 "{source}" -o "{obj}"'
            else:
                command=f'nasm -f elf64 "{source}" -o "{obj}"'
        elif lang=="c":
            command=f'cc -c "{source}" -o "{obj}"'
        elif lang=="java":
            command=f'javac -d "{_oc_prog_paths(project)["source"]}" "{source}"'
        elif lang in ("bash","python"):
            return False,f"{lang} is directly runnable and does not compile to an object file."
        else:
            return False,f"No deterministic compiler rule for language [{lang}]."
        content=(
            "#!/usr/bin/env bash\nset -e\n"
            f"# AItech v0.1.42 compile stage | project={project} | language={lang} | input={source.name}\n"
            f'mkdir -p "{_oc_prog_paths(project)["build"]}" "{_oc_prog_paths(project)["source"]}"\n'
            +command+"\n"+f'echo "{obj}"\n'
        )
        script.parent.mkdir(parents=True,exist_ok=True); script.write_text(content,encoding="utf-8")
        try: script.chmod(0o755)
        except OSError: pass
        _oc_prog_session_update(project,last_operation=f"configure {filename}",last_error="",progress=100,progress_label="CONFIGURE COMPLETE")
        _oc_prog_gui(project,100,"CONFIGURE COMPLETE",output=f"Generated compile script:\n{script.relative_to(CODE_ROOT)}\n{command}")
        return True,str(script.relative_to(CODE_ROOT))

    def _oc_prog_compile_file(project,filename):
        project=_oc_prog_safe(project); script=_oc_prog_compile_script(project,filename)
        if not script.is_file(): return False,f"No compile script for {filename}. Run configure<{filename}> first."
        _oc_prog_gui(project,10,"COMPILE START",output=f"$ {script}")
        try:
            result=subprocess.run([str(script)],cwd=str(script.parent),stdout=subprocess.PIPE,stderr=subprocess.PIPE,text=True,timeout=1800)
            output=((result.stdout or "")+("\n"+result.stderr if result.stderr else "")).strip() or f"exit={result.returncode}"
            if result.returncode!=0:
                _oc_prog_session_update(project,last_operation=f"compile {filename}",last_error=output,progress=100,progress_label="COMPILE FAILED")
                _oc_prog_gui(project,100,"COMPILE FAILED",output=output,error=output); return False,output
            _oc_prog_session_update(project,last_operation=f"compile {filename}",last_error="",progress=100,progress_label="COMPILE COMPLETE")
            _oc_prog_gui(project,100,"COMPILE COMPLETE",output=output); return True,output
        except Exception as exc:
            msg=str(exc); _oc_prog_gui(project,0,"COMPILE ERROR",output=msg,error=msg); return False,msg

    def _oc_prog_build_file(project,filename):
        project=_oc_prog_safe(project)
        if not _oc_prog_open(project): return False,f"Project {project} is not running. Use prog resume {project}."
        meta=_oc_prog_meta(project); lang=str(meta.get("language","")).lower(); obj=_oc_prog_object(project,filename); binary=_oc_prog_binary(project,filename)
        if lang=="java":
            class_dir=_oc_prog_paths(project)["source"]; classes=list(class_dir.glob("*.class"))
            if not classes: return False,f"No compiled .class files found. Run compile<{filename}> first."
            manifest=_oc_prog_paths(project)["configure"]/"MANIFEST.MF"; main_class=Path(filename).stem
            manifest.write_text(f"Main-Class: {main_class}\n",encoding="utf-8")
            cmd=["jar","cfm",str(binary),str(manifest),"-C",str(class_dir),"."]
        else:
            if not obj.is_file(): return False,f"Object file not found: {obj.relative_to(CODE_ROOT)}. Run compile<{filename}> first."
            if lang=="asm":
                host_os=str(meta.get("host_os",sys.platform)).lower(); host_arch=str(meta.get("host_arch","")).lower()
                cmd=(["clang"]+(["-arch","arm64"] if host_os=="darwin" and host_arch in ("arm64","aarch64") else [])+[str(obj),"-o",str(binary)]) if host_os=="darwin" else ["ld",str(obj),"-o",str(binary)]
            elif lang=="c": cmd=["cc",str(obj),"-o",str(binary)]
            else: return False,f"No deterministic linker rule for language [{lang}]."
        binary.parent.mkdir(parents=True,exist_ok=True); _oc_prog_gui(project,15,"BUILD START",output="$ "+" ".join(cmd))
        try:
            result=subprocess.run(cmd,cwd=str(_oc_prog_paths(project)["build"]),stdout=subprocess.PIPE,stderr=subprocess.PIPE,text=True,timeout=1800)
            output=((result.stdout or "")+("\n"+result.stderr if result.stderr else "")).strip() or f"exit={result.returncode}"
            if result.returncode!=0:
                _oc_prog_session_update(project,last_operation=f"build {filename}",last_error=output,progress=100,progress_label="BUILD FAILED")
                _oc_prog_gui(project,100,"BUILD FAILED",output=output,error=output); return False,output
            if binary.is_file():
                try: binary.chmod(0o755)
                except OSError: pass
            _oc_prog_session_update(project,last_operation=f"build {filename}",last_error="",progress=100,progress_label="BUILD COMPLETE")
            _oc_prog_gui(project,100,"BUILD COMPLETE",output=f"{output}\n{binary.relative_to(CODE_ROOT)}")
            return True,str(binary.relative_to(CODE_ROOT))
        except Exception as exc:
            msg=str(exc); _oc_prog_gui(project,0,"BUILD ERROR",output=msg,error=msg); return False,msg

    def _oc_prog_test_file(project,filename):
        import shutil,shlex
        project=_oc_prog_safe(project); binary=_oc_prog_binary(project,filename)
        if not binary.is_file(): return False,f"Built program not found: {binary.relative_to(CODE_ROOT)}. Run build<{filename}> first."
        lang=str(_oc_prog_meta(project).get("language","")).lower()
        if lang=="java" and binary.suffix.lower()==".jar": cmd=["java","-jar",str(binary)]
        elif binary.suffix.lower()==".py": cmd=[sys.executable,str(binary)]
        elif binary.suffix.lower()==".sh": cmd=["bash",str(binary)]
        else: cmd=[str(binary)]
        quoted=" ".join(shlex.quote(x) for x in cmd)
        try:
            if sys.platform=="darwin":
                script=f'tell application "Terminal" to do script {json.dumps(quoted)}'
                subprocess.Popen(["osascript","-e",script],stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
            elif os.name=="nt":
                subprocess.Popen(["cmd","/c","start","cmd","/k"]+cmd)
            else:
                terminal=next((x for x in ("x-terminal-emulator","gnome-terminal","konsole","xterm") if shutil.which(x)),None)
                if not terminal: return False,"No supported terminal emulator found."
                args=[terminal]
                if terminal=="gnome-terminal": args+=["--","bash","-lc",quoted+"; echo; read -p 'Press Enter to close...'"]
                else: args+=["-e","bash","-lc",quoted+"; echo; read -p 'Press Enter to close...'"]
                subprocess.Popen(args)
            _oc_prog_session_update(project,last_operation=f"test {filename}",last_error="",progress=100,progress_label="TEST LAUNCHED")
            _oc_prog_gui(project,100,"TEST LAUNCHED",output=f"New terminal: {quoted}"); return True,quoted
        except Exception as exc:
            msg=str(exc); _oc_prog_gui(project,0,"TEST ERROR",output=msg,error=msg); return False,msg

    def _oc_prog_list_code(folder):
        raw=str(folder or "").strip().strip("<>").replace("\\","/") or "."
        if raw.startswith("/") or ".." in Path(raw).parts: return False,"list folder must stay inside AItech/code."
        target=(CODE_ROOT/raw).resolve(); root=CODE_ROOT.resolve()
        if target!=root and root not in target.parents: return False,"list folder must stay inside AItech/code."
        if not target.is_dir(): return False,f"Folder not found under code/: {raw}"
        rows=[]
        for child in sorted(target.iterdir(),key=lambda x:x.name.lower()):
            try: stamp=time.strftime("%Y-%m-%d %H:%M:%S",time.localtime(child.stat().st_mtime))
            except OSError: stamp="unknown"
            rows.append(f"{'dir' if child.is_dir() else 'file':4}  {child.name}  {stamp}")
        return True,(f"code/{raw.rstrip('/')}\n" if raw!="." else "code/\n")+("\n".join(rows) if rows else "(empty)")

    def _oc_prog_build(project):
        project=_oc_prog_safe(project)
        if not _oc_prog_open(project):
            return False,f"Project {project} is not running. Use prog start/resume {project}."
        script=_oc_prog_paths(project)["configure"]/"build.sh"
        if not script.is_file():
            msg=f"No configure/build.sh for {project}."
            _oc_prog_session_update(project,last_operation="build",last_error=msg,progress=0,progress_label="BUILD FAILED")
            _oc_prog_gui(project,0,"BUILD FAILED",output=msg,error=msg)
            return False,msg
        try:
            _oc_prog_session_update(project,last_operation="build",last_error="",progress=10,progress_label="BUILD START")
            _oc_prog_gui(project,10,"BUILD START",output=f"$ {script}")
            _oc_prog_gui(project,40,"COMPILING",output=f"Build script running: {script}")
            result=subprocess.run([str(script)],cwd=str(script.parent),text=True,stdout=subprocess.PIPE,stderr=subprocess.PIPE,timeout=1800)
            output=((result.stdout or "")+("\n"+result.stderr if result.stderr else "")).strip() or f"exit={result.returncode}"
            _oc_prog_record_tokens(project,_oc_prog_estimate_tokens(output),"build")
            if result.returncode==0:
                _oc_prog_session_update(project,last_operation="build",last_error="",progress=100,progress_label="BUILD COMPLETE")
                _oc_prog_gui(project,100,"BUILD COMPLETE",output=output)
                return True,output
            _oc_prog_session_update(project,last_operation="build",last_error=output,progress=100,progress_label="BUILD FAILED")
            _oc_prog_gui(project,100,"BUILD FAILED",output=output,error=output)
            return False,output
        except Exception as exc:
            msg=str(exc); _oc_prog_session_update(project,last_operation="build",last_error=msg,progress=0,progress_label="BUILD ERROR")
            _oc_prog_gui(project,0,"BUILD ERROR",output=msg,error=msg)
            return False,msg

    def _oc_prog_run(project):
        project=_oc_prog_safe(project)
        if not _oc_prog_open(project):
            return False,f"Project {project} is not running. Use prog start/resume {project}."
        meta=_oc_prog_meta(project); pdir=_oc_prog_paths(project)["program"]
        if not pdir.is_dir(): return False,"Program folder missing."
        files=[x for x in pdir.iterdir() if x.is_file() and x.name not in ("aitech_project.json",)]
        if not files:
            msg="No runnable program artifact found."; _oc_prog_gui(project,0,"RUN FAILED",output=msg,error=msg); return False,msg
        language=meta.get("language","")
        target=next((x for x in files if x.suffix.lower()==".jar"),files[0]) if language=="java" else files[0]
        try:
            if language=="java" and target.suffix.lower()==".jar": cmd=["java","-jar",str(target)]
            elif target.suffix.lower()==".py": cmd=[sys.executable,str(target)]
            elif target.suffix.lower()==".sh": cmd=["bash",str(target)]
            else: cmd=[str(target)]
            _oc_prog_gui(project,20,"RUNNING",output="$ "+" ".join(cmd))
            result=subprocess.run(cmd,cwd=str(pdir),stdout=subprocess.PIPE,stderr=subprocess.PIPE,text=True,timeout=1800)
            output=((result.stdout or "")+("\n"+result.stderr if result.stderr else "")).strip() or f"exit={result.returncode}"
            _oc_prog_record_tokens(project,_oc_prog_estimate_tokens(output),"run")
            if result.returncode==0:
                _oc_prog_session_update(project,last_operation="run",last_error="",progress=100,progress_label="RUN COMPLETE")
                _oc_prog_gui(project,100,"RUN COMPLETE",output=output); return True,output
            _oc_prog_session_update(project,last_operation="run",last_error=output,progress=100,progress_label="RUN FAILED")
            _oc_prog_gui(project,100,"RUN FAILED",output=output,error=output); return False,output
        except Exception as exc:
            msg=str(exc); _oc_prog_gui(project,0,"RUN ERROR",output=msg,error=msg); return False,msg

    def _oc_prog_status(project):
        project=_oc_prog_safe(project)
        return {
            "metadata":_oc_prog_meta(project),
            "session":_oc_prog_session(project),
            "tokens":_oc_prog_ledger(project),
            "paths":{stage:str(path) for stage,path in _oc_prog_paths(project).items()},
            "files":{stage:sorted([x.name for x in path.iterdir()]) if path.is_dir() else [] for stage,path in _oc_prog_paths(project).items()},
        }

    # -------------------------------------------------------------------------
    # IDLE DAEMON 
    # -------------------------------------------------------------------------
    def idle_background_daemon():
        global last_user_activity, idle_daemon_running, daemon_status
        global bg_tokens_total, manual_trigger, ui_paused, idle_cycle_count

        # Block until "go" is issued. The thread is always alive but only
        # processes ticks while idle_daemon_running is True.
        while True:
            if not idle_daemon_running:
                time.sleep(0.5)
                continue
            # ── inner cycle (mirrors original while idle_daemon_running loop) ──
            # Base heartbeat — scaled by metabolic stance multiplier
            time.sleep(3.0 / max(0.1, idle_speed_multiplier))
            # A trash route is maintenance-triggered rather than merely an idle
            # optimization. Handle it even if the ordinary daemon UI is paused.
            if trash_wake_requested.is_set():
                trash_wake_requested.clear()
                recycled = 0
                for _ in range(243):
                    if not process_egr_valve():
                        break
                    recycled += 1
                try:
                    if os.path.exists(TRASH_XTX) and os.path.getsize(TRASH_XTX) > 0:
                        trash_wake_requested.set()
                except OSError:
                    pass
                if recycled:
                    update_gui_chat("SYS", f"Orchestrator WAKE recycled {recycled} trash fragment(s)")
                    try:
                        orchestrator_ponder()
                    except Exception:
                        pass

            if daemon_status == "PAUSED" or ui_paused:
                continue

            # ── FAST EGR VALVE TICK (every cycle) ────────────────────────────
            # Drain one entropy token from trash.xtx into the EGR ledger.
            process_egr_valve()
            idle_cycle_count += 1

            # ── SLOW EGR VALVE TICK (every 3 cycles) ─────────────────────────
            if idle_cycle_count % 3 == 0:
                process_egr_valve()

            # ── COLLISION SCAN TICK (every 5 cycles) ──────────────────────────
            # Check shared write ledger for concurrent writes from both engines.
            # Qwen compares content: different topic → ok; same topic → resolve.
            if idle_cycle_count % 5 == 0:
                try:
                    scan_write_ledger_for_collisions()
                except Exception:
                    pass

            # ── SWAP ARCHIVIST TICK (every 6 cycles) ─────────────────────────
            # Losslessly archive the oldest swap.txt chunk into semantic stores.
            # Uses the orchestrator's Qwen access; does not need the local model.
            if idle_cycle_count % 6 == 0:
                try:
                    orchestrator_process_swap()
                except Exception:
                    pass

            # ── PONDER TICK (every 7 cycles) ─────────────────────────────────
            # Generate a base+mutated prompt pair, compute interest score, and
            # forward the ponder result to the chat engine via IPC.
            if idle_cycle_count % 7 == 0:
                try:
                    orchestrator_ponder()
                except Exception:
                    pass

            # ── WAKE:QWEN TICK (every 13 cycles) ─────────────────────────────
            # Ask the chat engine's local model to generate an abstract thought
            # via IPC, then interpret it here with the cloud model.
            if idle_cycle_count % 13 == 0:
                try:
                    abstract = roomate_ipc(
                        "QUERY:Generate a short abstract question based on your current entropy state."
                    )
                    if abstract and not abstract.startswith("ERR:"):
                        res = completion(
                            model=LOCAL_MODEL,
                            messages=[{
                                "role": "user",
                                "content": (
                                    f"Local subconscious produced: '{abstract}'. "
                                    "Interpret briefly and route any useful facts "
                                    "or decisions as <file> tags."
                                )
                            }],
                            api_base=MODEL_CONFIGS[LOCAL_MODEL]["api_base"]
                        )
                        if res.usage:
                            bg_tokens_total += res.usage.total_tokens
                        update_gui_chat("SYS", f"Wake:Qwen result ingested.")
                except Exception:
                    pass

            # ── NOTEBOOK ARCHIVIST TICK (original orchestrator function) ──────
            # Processes raw notebook files into the Reference Manual whenever
            # 45 seconds of user inactivity have elapsed or a manual trigger fires.
            time_elapsed = time.time() - last_user_activity
            if manual_trigger or time_elapsed > 45.0:
                raw_notes = list(NOTEBOOKS_DIR.glob("*.raw.txt"))
                if raw_notes:
                    daemon_status = "PROCESSING"
                    draw_pinned_header()
                    target_note = raw_notes[0]
                    try:
                        note_content = target_note.read_text(encoding="utf-8", errors="ignore")
                        if note_content.strip():
                            synth_prompt = (
                                "Extract key tools, CLI flags, procedures, or architectural rules "
                                "from this raw note. Format as a concise Markdown entry for a "
                                f"Reference Manual.\n\nContent:\n{note_content[:2000]}"
                            )
                            res = completion(
                                model=LOCAL_MODEL,
                                messages=[{"role": "user", "content": synth_prompt}],
                                api_base=MODEL_CONFIGS[LOCAL_MODEL]["api_base"]
                            )
                            if res.usage:
                                bg_tokens_total += res.usage.total_tokens
                            summary = res.choices[0].message.content.strip()

                            with open(REF_MANUAL_PATH, "a", encoding="utf-8") as f:
                                f.write(
                                    f"\n### Ingested: "
                                    f"{target_note.stem.replace('.raw', '')} "
                                    f"| Author: Qwen (Daemon)\n{summary}\n"
                                )
                            clean_stem = re.sub(r'[^a-zA-Z0-9_]', '_', target_note.stem)
                            (TRAIN_BUFFER_DIR / f"{clean_stem}.txt").write_text(
                                summary, encoding="utf-8"
                            )
                        target_note.rename(
                            NOTEBOOKS_DIR /
                            f"{target_note.stem.replace('.raw', '')}.processed.md"
                        )
                    except Exception:
                        pass

                manual_trigger = False
                last_user_activity = time.time()
                if daemon_status != "PAUSED":
                    daemon_status = "IDLE"
                draw_pinned_header()

            time.sleep(1.0)
            # ── end of inner cycle ─────────────────────────────────────────

    # -------------------------------------------------------------------------
    # COMPANION INGESTION & CONTEXT ENGINE
    # -------------------------------------------------------------------------
    def ingest_file_to_companion(file_path_str):
        clean_path = file_path_str.strip().strip("'\"")
        src = Path(clean_path).expanduser().resolve()
        if not src.exists(): return f"[!] File not found: {src}"

        category = "general"
        ext = src.suffix.lower()

        if ext in [".txt", ".md", ".sh", ".py", ".c", ".cpp", ".h"]:
            category = "code_and_text"
            extracted_text = src.read_text(encoding="utf-8", errors="ignore")
        elif ext == ".pdf":
            category = "documentation_manuals"
            if PYPDF_AVAILABLE:
                try:
                    reader = pypdf.PdfReader(str(src))
                    extracted_text = "\n".join([page.extract_text() or "" for page in reader.pages])
                except Exception as e: extracted_text = f"[PDF Error: {e}]"
            else: extracted_text = f"[PDF Detected. Install 'pypdf' for text extraction.]"
        elif ext in [".png", ".jpg", ".jpeg"]:
            category = "visual_media"
            extracted_text = f"[Image Detected: {src.name}]"
        else:
            category = "binary_assets"
            extracted_text = f"[Binary/Unrecognized Asset: {src.name}]"

        timestamp = int(time.time())

        # INTAKE POLICY — free use, not duplication. An absorbed source is read
        # for what it means, the way an author reads for inspiration without
        # reproducing the work. What is retained is DERIVED: a structural
        # digest, vocabulary, entities, and provenance sufficient to cite the
        # source without reprinting it. The source text itself is NOT kept as a
        # note and the original file is NOT copied into the companion tree.
        #
        # What could not be reduced to derived observations is routed to the
        # internal dgapi overflow store inside session.noq as an unresolved
        # work queue, to be reinterpreted on later processing loops and drained
        # as fragments resolve. Retention of raw material and of binary assets
        # is delegated to disk_orchestrator.py, the resident administrator,
        # which holds and sequences them under its own archive discipline.
        # See the generated intake_policy.txt and dgapi_duality.txt maps.
        digest = _derive_intake_observations(src, category, extracted_text)
        dest_note = NOTEBOOKS_DIR / f"{src.stem}_{timestamp}.derived.txt"
        dest_note.write_text(digest, encoding="utf-8")

        fragments = _queue_intake_overflow(src, category, extracted_text, timestamp)

        return (f"[✓] Absorbed '{src.name}' as derived observations. "
                f"{fragments} passage(s) queued to overflow for interpretation.")

    def _derive_intake_observations(src, category, extracted_text):
        """Structural and lexical observations only — never the source text."""
        text = extracted_text or ""
        words = re.findall(r"[A-Za-z][A-Za-z'-]{2,}", text)
        lowered = [w.lower() for w in words]
        stop = {
            "the","and","that","for","with","this","from","have","has","was","were",
            "are","not","but","they","their","them","its","his","her","she","him",
            "you","your","all","any","can","will","would","which","when","what",
            "there","been","one","two","out","who","how","into","than","then","also",
        }
        freq = {}
        for w in lowered:
            if w in stop:
                continue
            freq[w] = freq.get(w, 0) + 1
        vocabulary = sorted(freq.items(), key=lambda kv: (-kv[1], kv[0]))[:40]
        # Entity candidates: capitalised runs that are not sentence-initial only.
        entities = {}
        for m in re.finditer(r"\b([A-Z][a-z]{2,}(?:[ ]+[A-Z][a-z]{2,}){0,3})\b", text):
            name = m.group(1)
            if name.lower() in stop:
                continue
            entities[name] = entities.get(name, 0) + 1
        entity_list = sorted(entities.items(), key=lambda kv: (-kv[1], kv[0]))[:25]
        headings = re.findall(r"^\s{0,3}(?:#{1,6}\s+|\d+[.)]\s+)(.{3,80})$", text, re.M)[:25]

        lines_out = [
            f"--- DERIVED INTAKE OBSERVATIONS ---",
            f"SOURCE: {src.name}",
            f"CATEGORY: {category}",
            f"ABSORBED: {time.strftime('%Y-%m-%dT%H:%M:%S')}",
            f"PROVENANCE: user-supplied intake; free-use absorption; source not retained",
            "",
            f"[STRUCTURE] characters={len(text)} words={len(words)} "
            f"lines={text.count(chr(10)) + 1 if text else 0} "
            f"distinct_terms={len(freq)}",
            "",
            "[VOCABULARY] most frequent non-trivial terms and counts",
        ]
        lines_out += [f"  {w} = {c}" for w, c in vocabulary] or ["  (none)"]
        lines_out += ["", "[ENTITY CANDIDATES] UNCONFIRMED until corroborated"]
        lines_out += [f"  {n} = {c}" for n, c in entity_list] or ["  (none)"]
        lines_out += ["", "[STRUCTURAL MARKERS] headings or numbered sections observed"]
        lines_out += [f"  {h.strip()}" for h in headings] or ["  (none)"]
        lines_out += [
            "",
            "[STATUS] Derived observations only. The source work is not stored here.",
            "[STATUS] Unresolved passages are queued in session.noq/dgapi/overflow/.",
        ]
        return "\n".join(lines_out) + "\n"

    def _queue_intake_overflow(src, category, extracted_text, timestamp):
        """Queue unresolved passages inside the world for later interpretation.

        This is a work queue, not an archive: the orchestrator and the engines
        drain it as fragments are understood. It lives inside session.noq so the
        world boundary and the intake policy both hold.
        """
        text = (extracted_text or "").strip()
        if not text or category in ("visual_media", "binary_assets"):
            return 0
        try:
            overflow_dir = AITECH_ROOT / "session.noq" / "dgapi" / "overflow"
            overflow_dir.mkdir(parents=True, exist_ok=True)
        except Exception:
            return 0
        paragraphs = [p.strip() for p in re.split(r"\n\s*\n", text) if p.strip()]
        if not paragraphs:
            paragraphs = [text]
        target = overflow_dir / f"{src.stem}_{timestamp}.unresolved.txt"
        offset = 0
        rows = [
            f"--- UNRESOLVED INTAKE OVERFLOW ---",
            f"SOURCE: {src.name}",
            f"CATEGORY: {category}",
            f"STATUS: UNKNOWN — not yet understood; not fact; not memory",
            f"POLICY: drain as passages resolve; do not promote without interpretation",
            "",
        ]
        for idx, para in enumerate(paragraphs, 1):
            rows.append(f"[PASSAGE {idx} | offset {offset} | chars {len(para)}] UNRESOLVED")
            offset += len(para) + 2
        try:
            target.write_text("\n".join(rows) + "\n", encoding="utf-8")
        except Exception:
            return 0
        return len(paragraphs)

    def retrieve_companion_context(prompt_query, max_chars=2500):
        if not REF_MANUAL_PATH.exists(): return ""
        manual_content = REF_MANUAL_PATH.read_text(encoding="utf-8", errors="ignore")
        if len(manual_content) <= 300: return ""

        keywords = [w.lower() for w in re.findall(r'\b[a-zA-Z0-9_-]{4,}\b', prompt_query) if w.lower() not in ["look", "this", "what", "with", "from", "make"]]
        relevant_sections = []
        sections = manual_content.split("### ")
        for sec in sections[1:]:
            sec_lower = sec.lower()
            if any(kw in sec_lower for kw in keywords):
                relevant_sections.append("### " + sec.strip())

        if relevant_sections:
            combined = "\n\n".join(relevant_sections)
            return f"\n[COMPANION REFERENCE MANUAL KNOWLEDGE]\n{combined[:max_chars]}\n[/COMPANION REFERENCE MANUAL]\n"
        return ""

    # -------------------------------------------------------------------------
    # STANDARD PARSERS & ACTION EXECUTION
    # -------------------------------------------------------------------------
    def strip_markdown_fences(content):
        content = re.sub(r'^```[a-zA-Z]*\n', '', content.strip())
        content = re.sub(r'\n```$', '', content)
        return content.strip() + "\n"

    def parse_companion_commands(output_text, model_name):
        ingests = re.findall(r'<companion ingest="([^"]+)">.*?</companion>', output_text, re.DOTALL | re.IGNORECASE)
        notes = re.findall(r'<companion note="([^"]+)">(.*?)</companion>', output_text, re.DOTALL | re.IGNORECASE)

        if not ingests and not notes: return False

        print(f"\n[!] {model_name} is autonomously modifying the Virtual Companion:")
        for path in ingests: print(f"  [INGEST] -> {path}")
        for topic, _ in notes: print(f"  [MEMORIZE] -> Topic: {topic}")

        flush_input()
        choice = input("\nAllow Companion modifications? (y/n): ").strip().lower()
        if choice != 'y': return True

        for path in ingests:
            status = ingest_file_to_companion(path)
            print(f"    {status}")
            append_transcript("System", f"Autonomous Ingest: {status}")

        for topic, content in notes:
            summary = strip_markdown_fences(content)
            with open(REF_MANUAL_PATH, "a", encoding="utf-8") as f:
                f.write(f"\n### Autonomous Note: {topic} | Author: {model_name}\n{summary}\n")
            print(f"    ✓ Wrote note '{topic}' directly to Reference Manual.")

        return True

    def parse_memory_reclassification(output_text, model_name):
        """
        Agent proposal syntax:
          <memory reclass="definitions.txt->almanac.txt" reason="...">content</memory>

        User approval remains required before files are modified.
        """
        matches = re.findall(
            r'<memory\s+reclass="([^"]+)->([^"]+)"\s+reason="([^"]+)">(.*?)</memory>',
            output_text,
            re.DOTALL | re.IGNORECASE
        )

        if not matches:
            return False

        print(f"\n[!] {model_name} proposed semantic-memory reclassification:")

        roots = [
            NOQ_DIR / "data" / "memory",
            NOQ_DIR / "dgapi" / "datas",
            NOQ_DIR / "dgapi" / "virtual",
        ]

        proposals = []

        for src_name, dst_name, reason, content in matches:
            src_name = src_name.strip()
            dst_name = dst_name.strip()
            content = content.strip()

            src_path = next((root / src_name for root in roots if (root / src_name).exists()), None)

            dst_path = None
            for root in roots:
                candidate = root / dst_name
                if candidate.exists():
                    dst_path = candidate
                    break

            if dst_path is None and dst_name in MEMORY_SEMANTICS:
                dst_path = canonical_memory_path(dst_name)

            if src_path is None or dst_path is None:
                print(f"  [SKIP] unresolved path: {src_name} -> {dst_name}")
                continue

            print(f"  {src_name} -> {dst_name} | {reason}")
            proposals.append((src_path, dst_path, reason, content))

        if not proposals:
            return True

        flush_input()
        choice = input("\nAllow these semantic-memory promotions/duplicates? (y/n): ").strip().lower()

        if choice != "y":
            return True

        for src_path, dst_path, reason, content in proposals:
            record = build_semantic_reclassification_note(
                src_path.name,
                dst_path.name,
                content,
                reason
            )

            append_semantic_memory(
                dst_path,
                "\n" + record,
                what=f"reclassified entry from {src_path.name}",
                why=reason
            )

            append_semantic_memory(
                src_path,
                (
                    "\n[RECLASSIFICATION_NOTE]\n"
                    f"timestamp: {time.strftime('%Y-%m-%dT%H:%M:%S')}\n"
                    f"destination: {dst_path.name}\n"
                    f"reason: {reason}\n"
                    f"content_reference: {content[:240]}\n"
                    "[/RECLASSIFICATION_NOTE]\n"
                ),
                what="reclassification provenance",
                why=f"preserve source history after promotion to {dst_path.name}"
            )

        return True


    def parse_aitech_commands(output_text, model_name):
        aitech_calls = re.findall(r'<aitech tool="([^"]+)">(.*?)</aitech>', output_text, re.DOTALL)
        if not aitech_calls: return False

        print(f"\n[!] {model_name} is accessing the AItech Peripheral Notebook:")
        tool_map = {"graph_data": "session.noq/dgapi/src/prepare_graph_data.py", "train_base": "session.noq/dgapi/src/train_base_multimodal_decayv2.py", "train_knowledge": "session.noq/dgapi/src/train_m_K_e.py"}
        commands_to_run = []
        for tool, _ in aitech_calls:
            tool = tool.strip()
            if tool in tool_map:
                print(f"  [PERIPHERAL] -> Capability: {tool}")
                commands_to_run.append(f"source venv/bin/activate && python3.12 {tool_map[tool]}")

        if not commands_to_run: return False

        flush_input()
        choice = input("\nAllow execution of these AItech tools? (y/n): ").strip().lower()
        if choice != 'y': return True

        for cmd in commands_to_run:
            try: subprocess.run(cmd, shell=True, cwd=str(AITECH_DIR))
            except Exception as e: print(f"[!] Error: {e}")
        return True

    def parse_roomate_queries(output_text, model_name):
        """Intercepts queries the agent made to the local AItech daemon."""
        queries = re.findall(r'<roomate query="([^"]+)">', output_text, re.IGNORECASE)
        cmds = re.findall(r'<roomate cmd="([^"]+)">', output_text, re.IGNORECASE)

        results = []
        if queries or cmds:
            print(f"\n[!] {model_name} is consulting the Local Roomate (AItech IPC)...")

            for q in queries:
                print(f" [QUERY] -> {q}")
                res = roomate_ipc(f"QUERY:{q}")
                print(f" [RESPONSE] <- {res[:100]}...")
                results.append("Roomate replied to query '{q}': {res}")

            for c in cmds:
                print(f" [CMD] -> {c}")
                res = roomate_ipc(f"CMD:{c}")
                print(f" [RESPONSE] <- {res}")
                results.append(f"Roomate replied to cmd '{c}': {res}")

        return "\n\n".join(results)

    def parse_and_execute_actions(output_text, model_name):
        parse_companion_commands(output_text, model_name)
        parse_aitech_commands(output_text, model_name)
        parse_memory_reclassification(output_text, model_name)

        files_to_write = re.findall(r'<file path="([^"]+)">\s*(.*?)\s*</file>', output_text, re.DOTALL)
        commands_to_run = re.findall(r'<exec dir="([^"]+)">\s*(.*?)\s*</exec>', output_text, re.DOTALL)

        generated_files = []

    # --- THE MARKDOWN SAFETY NET ---
        if not files_to_write and not commands_to_run:
            markdown_blocks = re.findall(r'```(python|bash|sh|c|cpp|yaml|json|txt|text|md|markdown|html|js|css)\n(.*?)\n```', output_text, re.DOTALL | re.IGNORECASE)
            if markdown_blocks:
                print(f"\n[!] {model_name} generated content but forgot the XML workspace tags.")
                for lang, code in markdown_blocks:
                    print(f"  [FOUND {lang.upper()} BLOCK] -> {code[:50].strip()}...")

                    flush_input()
                    if lang.lower() in ['bash', 'sh']:
                        ans = input(f"Execute this {lang} command in Local/ ? (y/n): ").strip().lower()
                        if ans == 'y':
                            local_dir = ROOT_DIR / "Local"
                            local_dir.mkdir(parents=True, exist_ok=True)
                            print(f"    ➜ Running bash command...")
                            subprocess.run(code, shell=True, cwd=str(local_dir))
                            update_gui_chat("CLOUD", "Executed fallback bash block")
                    else:
                        ans = input("Save this code/text? (Type 'n' to skip, or type a filename like 'script.py'): ").strip()
                        if ans.lower() != 'n' and ans != '':
                            save_path = ROOT_DIR / "Local" / ans
                            save_path.parent.mkdir(parents=True, exist_ok=True)
                            save_path.write_text(code.strip() + "\n", encoding="utf-8")
                            print(f"    ✓ Saved to {save_path}")
                            generated_files.append(str(save_path))

                if generated_files:
                    print("\n=== Workspace Summary ===")
                    for f in generated_files: print(f"  ✓ Generated: {f}")
                return
        # -------------------------------

        if not files_to_write and not commands_to_run: return

        print(f"\n[!] {model_name} requested workspace actions:")
        for path, _ in files_to_write: print(f"  [WRITE]  -> {(ROOT_DIR / path).resolve()}")
        for exec_dir, cmd_block in commands_to_run:
            cmds = [c.strip() for c in strip_markdown_fences(cmd_block).split('\n') if c.strip() and not c.strip().startswith('#')]
            for cmd in cmds: print(f"  [EXEC]   -> (in {exec_dir}/) {cmd}")

        flush_input()
        choice = input("\nApprove actions? (y/n): ").strip().lower()
        if choice != 'y': return

        for path, content in files_to_write:
            full_path = (ROOT_DIR / path).resolve()
            if ROOT_DIR in full_path.parents:
                full_path.parent.mkdir(parents=True, exist_ok=True)
                with open(full_path, "w", encoding="utf-8") as f: f.write(strip_markdown_fences(content))
                print(f"    ✓ Wrote {full_path.name}")
                generated_files.append(str(full_path))

        for exec_dir, cmd_block in commands_to_run:
            full_dir = (ROOT_DIR / exec_dir).resolve()
            if ROOT_DIR in full_dir.parents or full_dir == ROOT_DIR:
                full_dir.mkdir(parents=True, exist_ok=True)
                cmds = [c.strip() for c in strip_markdown_fences(cmd_block).split('\n') if c.strip() and not c.strip().startswith('#')]
                for cmd in cmds:
                    print(f"    ➜ Running: {cmd}")
                    subprocess.run(cmd, shell=True, cwd=str(full_dir))
                    update_gui_chat("CLOUD", f"Executed: {cmd}")

        if generated_files:
            print("\n=== Workspace Summary ===")
            for f in generated_files: print(f"  ✓ Generated: {f}")

    # -------------------------------------------------------------------------
    # CORE EXECUTION ROUTINES
    # -------------------------------------------------------------------------
    def load_model_context(model_id):
        config = MODEL_CONFIGS.get(model_id, {})
        file_path = config.get("dir") / config.get("context_file")
        if file_path.is_file():
            try: return file_path.read_text(encoding="utf-8").strip()
            except: pass
        return ""

    def log_collaboration(model_id, task, result_summary):
        log_path = SHARED_DIR / "COLLABORATION_LOG.md"
        clean_name = MODEL_CONFIGS.get(model_id, {}).get("name", model_id)
        try:
            with open(log_path, "a", encoding="utf-8") as f:
                f.write(f"- **{clean_name}**: {task}\n  - *Action:* {result_summary}\n")
        except: pass

    def triage_task(prompt):
        if not active_cloud_models: return LOCAL_MODEL
        options = ", ".join(active_cloud_models.keys())
        triage_prompt = f"Evaluate: If easy (boilerplate/formatting), reply 'LOCAL'. If complex, reply with best fit from: {options}. Task: {prompt}"
        try:
            res = completion(model=LOCAL_MODEL, messages=[{"role": "user", "content": triage_prompt}], api_base=MODEL_CONFIGS[LOCAL_MODEL]["api_base"])
            decision = res.choices[0].message.content.strip().upper()
            for key, model_id in active_cloud_models.items():
                if key in decision: return model_id
            return LOCAL_MODEL
        except: return LOCAL_MODEL

    def execute_prompt(prompt, programmer_project=None, capture_only=False):
        global fg_tokens_total, conversation_history
        display_prompt = prompt
        if programmer_project:
            programmer_project=_oc_prog_safe(programmer_project)
            if not _oc_prog_open(programmer_project):
                print(f"[PROGRAMMER/PROG] Project {programmer_project} is not running. Use prog start/resume first.")
                return None
            prompt=_oc_prog_generation_context(programmer_project,prompt)
            _oc_prog_session_update(programmer_project,last_operation="generation",last_error="",progress=5,progress_label="GENERATION START")
            _oc_prog_gui(programmer_project,5,"GENERATION START")
        current_model = triage_task(prompt)
        task_snippet = prompt[:50].replace('\n', ' ') + "..."
        companion_context = retrieve_companion_context(prompt)
        semantic_context = semantic_memory_context_for_prompt(prompt)
        self_source_context = orchestrator_self_source_reference(prompt, max_chars=18000)
        contributor_context = (
            orchestrator_contributor_reference(prompt, max_chars=7000)
            if _oc_self_question(prompt) else ""
        )

        while current_model:
            config = MODEL_CONFIGS[current_model]
            clean_name = config["name"]
            model_dir_name = config["dir"].name
            print(f"[-] Assigned to: {clean_name}")
            if not capture_only and display_prompt:
                # Render the user's prompt as its own visible history entry before
                # the selected model's response. Keep this block plain (non-bold)
                # green so it is visually distinct from model/output headings.
                print(f"\033[0;32m\n=== AITech ===\n{display_prompt}\033[0m")
                display_prompt = None

            agent_protocol = f"""
            You are an autonomous assistant.

            CRITICAL RULES:
            Use XML tags for actions. DO NOT use markdown ``` blocks for code files.

            1. Write & Exec:
            <file path="{model_dir_name}/script.py">...</file>
            <exec dir="{model_dir_name}">python3.12 script.py</exec>

            2. Consult yYour Local Roomate (AItech Engine IPC via port 5678):
            You can ask the local GGUF companion for insights, or check its stats. The orchestrator will inject the reply.
            <roomate query="Your question here"></roomate>
            <roomate cmd="stats"></roomate>
            <roomate cmd="wake"></roomate>

            3. AItech Engine:
            <aitech tool="graph_data|train_base|train_knowledge">optional data</aitech>

            4. Virtual Companion Mentoring & Memory:
            To permanently memorize a rule, correction, or how-to guide (especially to teach other agents):
            <companion note="Topic Name">Explanation and methodology here</companion>
            (Notes are automatically attributed to your model identity.)

            5. AItech Semantic Memory:
            Named memory .txt files are specialized semantic stores, not generic buckets.
            The selected GGUF may have been trained with the same conventions.
            Localized weights.txt values represent per-file word importance, not neural weights.
            Post-training understanding may reclassify or duplicate a specific entry into a better
            destination while preserving provenance in the source. Never randomly redistribute memory.

            Workspace:
            - Dedicated: '{model_dir_name}/'
            - Shared: 'Shared_Projects/'
            - Manual: 'Shared_Projects/Companion_Manual/REFERENCE_MANUAL.md'\n            - AIDev Root: '{ROOT_DIR}'\n            - Filesystem-selected GGUF: '{ACTIVE_GGUF_NAME}'
            """

            system_context = load_model_context(current_model)
            if self_source_context:
                system_context += (
                    "\n\n<CURRENT_AITECH_SELF_SOURCE>\n"
                    + self_source_context
                    + "\n</CURRENT_AITECH_SELF_SOURCE>"
                )
            if contributor_context:
                system_context += (
                    "\n\n<AITECH_CONTRIBUTOR_PROVENANCE>\n"
                    + contributor_context
                    + "\n</AITECH_CONTRIBUTOR_PROVENANCE>"
                )
            if programmer_project:
                agent_protocol += (
                    "\n\nPROGRAMMER HARD BINDING:\n"
                    f"You are operating the currently open AItech PROG project {programmer_project}. "
                    "The <AItechProgrammerProject> block in the user request is authoritative for language and paths. "
                    "Use <progfile> records only for project file edits. Do not use generic <file> records for this request, "
                    "and do not substitute another programming language."
                )
            full_system = (
                f"{system_context}\n"
                f"{companion_context}\n"
                f"{semantic_context}\n\n"
                f"{agent_protocol}"
            )
            messages = [{"role": "system", "content": full_system}] + conversation_history + [{"role": "user", "content": prompt}]

            try:
                if current_model == LOCAL_MODEL and KOBOLDCPP_URL and not DIRECT_GGUF_MODE:
                    local_prompt = (
                        f"{full_system}\n\n"
                        + "\n".join(
                            f"{m['role'].title()}: {m['content']}"
                            for m in conversation_history[-8:]
                        )
                        + f"\nUser: {prompt}\nAssistant:"
                    )
                    output = koboldcpp_generate(local_prompt)
                    response = None
                else:
                    response = completion(model=current_model, messages=messages, api_base=config["api_base"])
                    output = response.choices[0].message.content


                if response is not None and response.usage:
                    fg_tokens_total += response.usage.total_tokens
                    if programmer_project:
                        _oc_prog_record_tokens(programmer_project,response.usage.total_tokens,"model_generation")
                    draw_pinned_header()
                elif programmer_project:
                    _oc_prog_record_tokens(programmer_project,_oc_prog_estimate_tokens(prompt)+_oc_prog_estimate_tokens(output),"model_generation")
                if programmer_project:
                    _oc_prog_gui(programmer_project,65,"MODEL RESPONSE RECEIVED")

                if any(phrase in output.lower() for phrase in ["pass this task to", "requires the lead architect", "requires the", "offload"]):
                    print(f"\n[!] {clean_name} recognized complexity. Attempting partial resolution & handoff.")
                    target = None
                    if "gemini" in output.lower() and "ARCHITECT" in active_cloud_models: target = active_cloud_models["ARCHITECT"]
                    elif "claude" in output.lower() and "REFACTOR" in active_cloud_models: target = active_cloud_models["REFACTOR"]
                    elif "chatgpt" in output.lower() and "DEBUGGER" in active_cloud_models: target = active_cloud_models["DEBUGGER"]

                    if not target: 
                        for fb in ["ARCHITECT", "DEBUGGER", "REFACTOR"]:
                            if fb in active_cloud_models:
                                target = active_cloud_models[fb]
                                break

                    if target:
                        next_name = MODEL_CONFIGS[target]["name"]
                        print(f"[-] Rerouting workflow to {next_name}...")
                        prompt = (
                            f"Original Request: {prompt}\n\n"
                            f"Local Agent ({clean_name}) attempted this but requested help. Their partial notes:\n{output}\n\n"
                            f"Please take over and complete the task. "
                            f"IMPORTANT: If the Local Agent missed a concept or workflow, use the <companion note=\"Topic Name\"> "
                            f"tag to write a brief how-to guide so they learn how to handle this for next time."
                        )
                        current_model = target
                        continue
                    else:
                        print("[!] No cloud agents available for handoff. Stopping cascade.")

                log_collaboration(current_model, task_snippet, "SUCCESS.")
                print(f"\n=== {clean_name.upper()} ===\n{output}\n==================\n")
                append_transcript(clean_name, output)

                conversation_history.append({"role": "user", "content": prompt})
                conversation_history.append({"role": "assistant", "content": output})
                if len(conversation_history) > 8: conversation_history = conversation_history[-8:]

                if capture_only:
                    return output

                # THE ROOMATE FEEDBACK LOOP
                roomate_feedback = parse_roomate_queries(output, clean_name)
                if roomate_feedback:
                    # If the agent asked the roomate something, we instantly feed the answer back in as a new prompt
                    prompt = f"[System: Local AItech IPC Response]\n{roomate_feedback}\n\nPlease proceed or analyze the roomate's response."
                    append_transcript("System", roomate_feedback)
                    continue

                if programmer_project:
                    _oc_prog_save_candidate(programmer_project,output,request=prompt,status="pending",source="generation")
                    ok,details=_oc_prog_apply_generation(programmer_project,output)
                    print(f"[PROGRAMMER/PROG] Structured generation {'APPLIED' if ok else 'REJECTED'}:")
                    for detail in details: print(f"  {detail}")
                else:
                    parse_and_execute_actions(output, clean_name)
                return output

            except Exception as e:
                error_msg = str(e).lower()
                if any(term in error_msg for term in ["quota", "rate limit", "insufficient", "429", "credit", "balance is too low"]):
                    print(f"\n[!] ALERT: {clean_name} out of credits. Disabling from pool.")
                    keys_to_remove = [k for k, v in active_cloud_models.items() if v == current_model]
                    for k in keys_to_remove: del active_cloud_models[k]
                    current_model = triage_task(prompt)
                else:
                    print(f"[!] Error: {e}")
                    if programmer_project:
                        _oc_prog_session_update(programmer_project,last_error=str(e),progress=0,progress_label="GENERATION ERROR")
                        _oc_prog_gui(programmer_project,0,"GENERATION ERROR",output=str(e),error=str(e))
                    return None
        return None

    # -------------------------------------------------------------------------
    # INTERACTIVE LOOP
    # -------------------------------------------------------------------------
    import re as _re_mod
    _re_m_cmd = _re_mod.compile(r'^m\s+(\d+)$')

    def chat_loop():
        global last_user_activity, header_expanded, daemon_status, manual_trigger
        global ui_paused, conversation_history, idle_daemon_running, auto_stop_timer
        global developer_flow_paused, programmer_mode_enabled, active_programmer_project

        if os.environ.get("GEMINI_API_KEY"): active_cloud_models["ARCHITECT"] = ARCHITECT_MODEL
        if os.environ.get("ANTHROPIC_API_KEY"): active_cloud_models["REFACTOR"] = REFACTOR_MODEL
        if os.environ.get("OPENAI_API_KEY"): active_cloud_models["DEBUGGER"] = DEBUGGER_MODEL

        clear_and_init_ui()

        # Route all print() output into the scroll region so the header and
        # prompt pins are never overwritten by response text or daemon messages.
        _real_stdout = sys.stdout
        sys.stdout = _ScrollRegionWriter(_real_stdout)

        if semantic_memory_enabled:
            append_transcript(
                "System",
                (
                    f"Semantic memory enabled. Active GGUF: {ACTIVE_GGUF_NAME}. "
                    f"Schema: {MEMORY_SCHEMA_PATH}. Weights: {MEMORY_WEIGHTS_PATH}."
                )
            )

        daemon_thread = threading.Thread(target=idle_background_daemon, daemon=True)
        daemon_thread.start()

        while True:
            try:
                draw_pinned_header()
                if check_cpu_clutch():
                    time.sleep(7)
                    continue

                # Draw prompt at the pinned bottom row, then read input there.
                # input("") uses an empty string so the terminal doesn't double-draw
                # the prompt; we position the cursor at row N ourselves.
                _, rows = _term_size()
                _real_stdout.write(
                    f"\033[{rows};1H\033[K"           # move to bottom row, clear
                    "\033[1;32m[AIDev] > \033[0m"    # draw prompt
                )
                _real_stdout.flush()
                user_input = input("").strip()

                # After Enter, move cursor back into scroll region so response
                # output scrolls correctly between header and prompt.
                _move_to_scroll()
                last_user_activity = time.time()
                if not user_input: continue

                cmd = user_input.lower()

                if cmd in ["?", "menu", "help"]:
                    # ── BUILT-IN COMMAND REFERENCE ────────────────────────────
                    print("\n\033[1;36m" + "="*62)
                    print("  AIDev Cloud Orchestrator — Commands")
                    print("="*62 + "\033[0m")
                    print("  \033[1;33mDAEMON CONTROL\033[0m")
                    print("    go              Resume background archivist/Qwen/ponder flow")
                    print("    stop            Freeze autonomous archivist/Qwen/ponder flow; PROG remains available")
                    print("    m [N]           Run daemon for N minutes then stop")
                    print("    b               Manually trigger one notebook pass")
                    print("    1               Resume daemon (alias for go)")
                    print("    2               Pause daemon (alias for stop)")
                    print("  \033[1;33mCONVERSATION\033[0m")
                    print("    m / multi       Enter multi-line paste mode")
                    print("    k               Peer-review last assistant output")
                    print("    k: [directions] Peer-review with custom focus")
                    print("    history / h     Browse full chat transcript")
                    print("    look at this: [path]   Ingest a file into companion")
                    print("  \033[1;33mMODEL MANAGEMENT\033[0m")
                    print("    gemini          Reload Gemini into active pool")
                    print("    claude          Reload Claude into active pool")
                    print("    chatgpt         Reload ChatGPT into active pool")
                    active_str = " | ".join(active_cloud_models.keys()) or "Local Only"
                    print(f"    Active pool: \033[0;32m{active_str}\033[0m")
                    print(f"    GGUF: \033[0;32m{ACTIVE_GGUF_NAME}\033[0m")
                    print("  \033[1;33mSESSION\033[0m")
                    print("    ? / help        Show this command list")
                    print("    exit            Quit orchestrator")
                    # ── DYNAMIC COMMANDS from Reference Manual ────────────────
                    # Scan for commands or tools Qwen has documented during
                    # previous sessions — anything under a heading that contains
                    # 'command', 'tool', 'cli', or 'flag' in the Reference Manual.
                    if REF_MANUAL_PATH.exists():
                        try:
                            manual = REF_MANUAL_PATH.read_text(encoding="utf-8", errors="ignore")
                            import re as _re
                            # Extract ### headings that look like command docs
                            cmd_sections = _re.findall(
                                r"###\s+(.+?)\n(.*?)(?=###|\Z)",
                                manual, _re.DOTALL | _re.IGNORECASE
                            )
                            qwen_cmds = [
                                (h.strip(), body.strip()[:80])
                                for h, body in cmd_sections
                                if any(kw in h.lower() for kw in
                                       ["command", "tool", "cli", "flag", "run",
                                        "script", "usage", "invoke", "trigger"])
                            ]
                            if qwen_cmds:
                                print("  \033[1;33mQWEN-DOCUMENTED TOOLS (from Reference Manual)\033[0m")
                                for heading, snippet in qwen_cmds[:12]:
                                    print(f"    \033[0;35m{heading[:45]:<45}\033[0m  {snippet[:40]}")
                        except Exception:
                            pass
                    print("\033[1;36m" + "="*62 + "\033[0m\n")
                    header_expanded = not header_expanded
                    clear_and_init_ui()
                elif cmd == "exit": break

                elif cmd in ("prog","programmer","prog on","programmer on"):
                    programmer_mode_enabled = True
                    print(f"[PROGRAMMER/PROG] ON | shared root={CODE_ROOT}")
                    print("  prog new NAME LANGUAGE | prog start/resume/pause/stop NAME | prog prompt REQUEST")
                    print("  write = commit latest candidate | rewrite INSTRUCTIONS = revise candidate against current project")
                    print("  configure<file> | compile<file> | build<file> | test<file> | list<folder> (origin code/)")
                    print("  prog build/run [NAME] | prog status [NAME] | prog comment NAME TYPE NOTE | prog list | prog off")
                    if developer_flow_paused:
                        print("  Developer freeze active: no autonomous Qwen/archivist flow until GO.")

                elif cmd in ("prog off","programmer off"):
                    if active_programmer_project and _oc_prog_open(active_programmer_project):
                        _oc_prog_session_update(active_programmer_project,status="paused",last_operation="prog off",progress=0,progress_label="PAUSED")
                        _oc_prog_gui(active_programmer_project,0,"PAUSED")
                    programmer_mode_enabled = False
                    active_programmer_project = None
                    print("[PROGRAMMER/PROG] OFF (running project, if any, was paused)")

                elif re.match(r"^prog\s+(start|resume|pause|stop)\s+",user_input,re.I):
                    match=re.match(r"^prog\s+(start|resume|pause|stop)\s+([A-Za-z0-9._-]+)$",user_input,re.I)
                    if not match:
                        print("[PROGRAMMER/PROG] Usage: prog start|resume|pause|stop NAME")
                    else:
                        action=match.group(1).lower(); target=_oc_prog_safe(match.group(2))
                        if action=="start": ok,msg=_oc_prog_start(target,False)
                        elif action=="resume": ok,msg=_oc_prog_start(target,True)
                        elif action=="pause": ok,msg=_oc_prog_pause(target)
                        else: ok,msg=_oc_prog_stop(target)
                        if ok:
                            print(f"[PROGRAMMER/PROG] {target}: {action.upper()} -> {msg.get('status')}")
                            print(f"  language={msg.get('language')} | last={msg.get('last_updated_file') or '(none)'} @ {msg.get('last_updated_time') or '(none)'}")
                        else: print(f"[PROGRAMMER/PROG] {msg}")

                elif cmd == "write":
                    if not active_programmer_project:
                        print("[PROGRAMMER/PROG] No open project. Use prog start NAME.")
                    else:
                        ok,msg=_oc_prog_write_candidate(active_programmer_project)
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
                                ok,msg=_oc_prog_write_candidate(active_programmer_project,chosen)
                                print(f"[PROGRAMMER/PROG] write {'OK' if ok else 'FAILED'}: {msg}")
                        else:
                            print(f"[PROGRAMMER/PROG] write {'OK' if ok else 'FAILED'}: {msg}")

                elif re.match(r"^rewrite(?:\s+|$)",user_input,re.I):
                    if not active_programmer_project:
                        print("[PROGRAMMER/PROG] No open project. Use prog start NAME.")
                    else:
                        match=re.match(r"^rewrite(?:\s+(.+))?$",user_input,re.I|re.S)
                        instructions=(match.group(1) or "").strip() if match else ""
                        ok,msg=_oc_prog_rewrite_candidate(active_programmer_project,instructions)
                        if ok:
                            print(f"[PROGRAMMER/PROG] Rewritten candidate ready for {active_programmer_project}. Review it, then type write to commit.")
                            print(msg)
                        else:
                            print(f"[PROGRAMMER/PROG] rewrite FAILED: {msg}")

                elif any(re.match(rf"^{action}(?:\s+|<)([^>]+)>?$",user_input,re.I) for action in ("configure","compile","build","test","list")):
                    matched=None
                    for action in ("configure","compile","build","test","list"):
                        mm=re.match(rf"^{action}(?:\s+|<)([^>]+)>?$",user_input,re.I)
                        if mm:
                            matched=(action,mm.group(1).strip()); break
                    action,arg=matched
                    if not programmer_mode_enabled:
                        print("[PROGRAMMER/PROG] Enter prog mode first.")
                    elif action=="list":
                        ok,msg=_oc_prog_list_code(arg)
                        print(msg if ok else f"[PROGRAMMER/PROG] list FAILED: {msg}")
                    elif not active_programmer_project:
                        print(f"[PROGRAMMER/PROG] No open project for {action}. Use prog start NAME.")
                    else:
                        if action=="configure": ok,msg=_oc_prog_configure_file(active_programmer_project,arg)
                        elif action=="compile": ok,msg=_oc_prog_compile_file(active_programmer_project,arg)
                        elif action=="build": ok,msg=_oc_prog_build_file(active_programmer_project,arg)
                        else: ok,msg=_oc_prog_test_file(active_programmer_project,arg)
                        print(f"[PROGRAMMER/PROG] {action} {'OK' if ok else 'FAILED'}: {msg}")

                elif cmd == "prog list":
                    names=set()
                    for root in (CODE_SOURCE,CODE_CONFIGURE,CODE_BUILD,CODE_PROGRAM,CODE_COMMENTS):
                        if root.is_dir():
                            names.update(x.name for x in root.iterdir() if x.is_dir())
                    print("[PROGRAMMER/PROG] Projects: "+(", ".join(sorted(names)) if names else "(none)"))

                elif re.match(r"^prog\s+new\s+",user_input,re.I):
                    match=re.match(r"^prog\s+new\s+([A-Za-z0-9._-]+)\s+([A-Za-z0-9._+-]+)$",user_input,re.I)
                    if not match:
                        print("[PROGRAMMER/PROG] Usage: prog new NAME LANGUAGE")
                    else:
                        active_programmer_project=_oc_prog_safe(match.group(1))
                        ok,msg=_oc_prog_new(active_programmer_project,match.group(2))
                        programmer_mode_enabled=ok
                        if ok:
                            paths=msg
                            _ok,state=_oc_prog_start(active_programmer_project,False)
                            print(f"[PROGRAMMER/PROG] Created and STARTED {active_programmer_project}")
                            for stage,path in paths.items(): print(f"  {stage}: {path}")
                        else:
                            active_programmer_project=None
                            print(f"[PROGRAMMER/PROG] {msg}")

                elif re.match(r"^prog\s+status(?:\s+|$)",user_input,re.I):
                    match=re.match(r"^prog\s+status(?:\s+([A-Za-z0-9._-]+))?$",user_input,re.I)
                    target=_oc_prog_safe(match.group(1)) if match and match.group(1) else active_programmer_project
                    if not target:
                        print("[PROGRAMMER/PROG] No active project.")
                    else:
                        active_programmer_project=target
                        print(json.dumps(_oc_prog_status(target),indent=2))

                elif re.match(r"^prog\s+comment\s+",user_input,re.I):
                    match=re.match(r"^prog\s+comment\s+([A-Za-z0-9._-]+)\s+([A-Za-z0-9._+-]+)\s+(.+)$",user_input,re.I|re.S)
                    if not match:
                        print("[PROGRAMMER/PROG] Usage: prog comment NAME FILETYPE NOTE")
                    else:
                        active_programmer_project=_oc_prog_safe(match.group(1))
                        ok,msg=_oc_prog_comment(active_programmer_project,match.group(2),match.group(3))
                        programmer_mode_enabled=True
                        print(f"[PROGRAMMER/PROG] comment {'saved' if ok else 'FAILED'}: {msg}")

                elif re.match(r"^prog\s+prompt(?:\s+|$)",user_input,re.I):
                    prompt=user_input.split(None,2)[2].strip() if len(user_input.split(None,2))>=3 else ""
                    if not active_programmer_project:
                        print("[PROGRAMMER/PROG] No open project. Use prog start NAME or prog resume NAME.")
                    elif not _oc_prog_open(active_programmer_project):
                        print(f"[PROGRAMMER/PROG] {active_programmer_project} is {_oc_prog_session(active_programmer_project).get('status')}; use prog resume {active_programmer_project}.")
                    elif not prompt:
                        print("[PROGRAMMER/PROG] Usage: prog prompt <developer-directed request>")
                    else:
                        programmer_mode_enabled=True
                        _oc_prog_record_tokens(active_programmer_project,_oc_prog_estimate_tokens(prompt),"developer_prompt")
                        append_transcript("User (PROG explicit)",prompt)
                        print(f"[PROGRAMMER/PROG] Bound generation: project={active_programmer_project} language={_oc_prog_meta(active_programmer_project).get('language')}")
                        execute_prompt(prompt,programmer_project=active_programmer_project)

                elif re.match(r"^prog\s+build(?:\s+|$)",user_input,re.I):
                    match=re.match(r"^prog\s+build(?:\s+([A-Za-z0-9._-]+))?$",user_input,re.I)
                    target=_oc_prog_safe(match.group(1)) if match and match.group(1) else active_programmer_project
                    if not target:
                        print("[PROGRAMMER/PROG] No open project.")
                    elif active_programmer_project and target!=active_programmer_project:
                        print(f"[PROGRAMMER/PROG] Bound project is {active_programmer_project}; start {target} before building it.")
                    else:
                        active_programmer_project=target
                        ok,msg=_oc_prog_build(target); programmer_mode_enabled=True
                        print(f"[PROGRAMMER/PROG] build {'OK' if ok else 'FAILED'}: {msg}")

                elif re.match(r"^prog\s+run(?:\s+|$)",user_input,re.I):
                    match=re.match(r"^prog\s+run(?:\s+([A-Za-z0-9._-]+))?$",user_input,re.I)
                    target=_oc_prog_safe(match.group(1)) if match and match.group(1) else active_programmer_project
                    if not target:
                        print("[PROGRAMMER/PROG] No open project.")
                    elif active_programmer_project and target!=active_programmer_project:
                        print(f"[PROGRAMMER/PROG] Bound project is {active_programmer_project}; start {target} before running it.")
                    else:
                        active_programmer_project=target
                        ok,msg=_oc_prog_run(target); programmer_mode_enabled=True
                        print(f"[PROGRAMMER/PROG] run {'OK' if ok else 'FAILED'}: {msg}")

                elif cmd in ["m", "multi"]:
                    print("\033[1;33m[Multi-Line Mode] Paste your text below. Type 'END' on a new line to submit, or 'CANCEL' to abort.\033[0m")
                    lines = []
                    while True:
                        try:
                            line = input()
                            if line.strip() == "END": break
                            if line.strip() == "CANCEL":
                                lines = []
                                print("[-] Multi-line input aborted.")
                                break
                            lines.append(line)
                        except KeyboardInterrupt:
                            lines = []
                            print("[-] Multi-line input aborted.")
                            break

                    if lines:
                        multi_prompt = "\n".join(lines).strip()
                        if multi_prompt:
                            append_transcript("User (Multi-line)", multi_prompt)
                            if programmer_mode_enabled and active_programmer_project and _oc_prog_open(active_programmer_project):
                                execute_prompt(multi_prompt,programmer_project=active_programmer_project)
                            else:
                                execute_prompt(multi_prompt)
                    continue

                # --- THE NEW 'K' PEER-REVIEW ENGINE ---
                elif cmd == "k" or cmd.startswith("k:"):
                    # Fetch the last thing the assistant generated from memory
                    last_assistant_output = ""
                    for msg in reversed(conversation_history):
                        if msg["role"] == "assistant":
                            last_assistant_output = msg["content"]
                            break

                    if not last_assistant_output:
                        print("[-] No previous assistant output to review.")
                        continue

                    # Check for specific user directions
                    custom_directions = user_input[2:].strip() if cmd.startswith("k:") else ""

                    print("\n[+] Triggering Senior Peer-Review on previous output...")
                    if custom_directions:
                        review_prompt = (
                            f"Please act as a Senior Developer/Debugger. Peer-review the following output. "
                            f"Focus specifically on these directions: {custom_directions}\n\n"
                            f"Fix any bugs or logic errors, ensure it is fully functional, and output the corrected version "
                            f"using the proper <file> and <exec> tags.\n\n"
                            f"Previous Output to Review:\n{last_assistant_output}"
                        )
                    else:
                        review_prompt = (
                            f"Please act as a Senior QA/Debugger. Peer-review the following output for any logic errors, "
                            f"missing event listeners, or bugs. Fix it and output the corrected, fully functional version "
                            f"using the proper <file> and <exec> tags if applicable.\n\n"
                            f"Previous Output to Review:\n{last_assistant_output}"
                        )

                    append_transcript("User (Peer Review Request)", review_prompt)
                    execute_prompt(review_prompt)
                    continue
                # --------------------------------------

                elif cmd in ["history", "h"]:
                    with ui_lock:
                        ui_paused = True
                        # Restore full scroll, clear, hand off to less
                        _real_stdout.write("\033[r\033[2J\033[1;1H")
                        _real_stdout.flush()
                    # Temporarily restore real stdout so less / subprocess work
                    sys.stdout = _real_stdout
                    print("Opening scrollable history... (Press 'q' to exit viewer; Shift+Down jumps to newest chat)")
                    # less already maps Shift+Down (CSI 1;2B on common terminals) to
                    # its end-of-file action through the terminal keymap on many systems,
                    # but explicitly seed a LESSKEYIN file so AItech owns the binding.
                    # The binding sends the less command `G`, which jumps directly to EOF.
                    less_env = os.environ.copy()
                    lesskey_path = NOQ_DIR / "dgapi" / "system" / "history.lesskey"
                    try:
                        lesskey_path.parent.mkdir(parents=True, exist_ok=True)
                        lesskey_path.write_bytes(b"\x1b[1;2B G\n")
                        less_env["LESSKEYIN"] = str(lesskey_path)
                    except OSError:
                        pass
                    subprocess.run(["less", "-r", str(TRANSCRIPT_PATH)], env=less_env)
                    sys.stdout = _ScrollRegionWriter(_real_stdout)
                    with ui_lock: ui_paused = False
                    clear_and_init_ui()
                    continue

                elif cmd == "b":
                    manual_trigger = True
                    print("[+] Background daemon: one notebook pass triggered.")

                elif cmd in ["go", "1"]:
                    developer_flow_paused = False
                    idle_daemon_running = True
                    daemon_status = "IDLE"
                    draw_pinned_header()
                    print("[+] GO: background archivist/Qwen/ponder flow RESUMED from preserved state.")

                elif cmd in ["stop", "2"]:
                    developer_flow_paused = True
                    idle_daemon_running = False
                    daemon_status = "STOPPED"
                    if auto_stop_timer is not None:
                        try: auto_stop_timer.cancel()
                        except Exception: pass
                        auto_stop_timer = None
                    draw_pinned_header()
                    print("[-] STOP: autonomous archivist/Qwen/ponder flow PAUSED. PROG remains deterministic until GO.")

                elif _re_m_cmd.match(cmd):
                    # m [N] — run daemon for N minutes then auto-stop
                    import threading as _th
                    mins = int(_re_m_cmd.match(cmd).group(1))
                    if auto_stop_timer is not None:
                        try: auto_stop_timer.cancel()
                        except Exception: pass
                    idle_daemon_running = True
                    daemon_status = "IDLE"
                    draw_pinned_header()
                    def _auto_stop():
                        global idle_daemon_running, daemon_status, auto_stop_timer
                        idle_daemon_running = False
                        daemon_status = "STOPPED"
                        auto_stop_timer = None
                        draw_pinned_header()
                        with ui_lock:
                            sys.stdout.write(
                                f"\r\033[K[AIDev] Auto-stop after {mins}m. "
                                "Type 'go' to restart.\n[AIDev] > "
                            )
                            sys.stdout.flush()
                    auto_stop_timer = _th.Timer(mins * 60, _auto_stop)
                    auto_stop_timer.daemon = True
                    auto_stop_timer.start()
                    print(f"[+] Background daemon running for {mins} minute(s). Auto-stop scheduled.")

                elif cmd == "gemini": active_cloud_models["ARCHITECT"] = ARCHITECT_MODEL; print("[+] Gemini reloaded.")
                elif cmd == "claude": active_cloud_models["REFACTOR"] = REFACTOR_MODEL; print("[+] Claude reloaded.")
                elif cmd == "chatgpt": active_cloud_models["DEBUGGER"] = DEBUGGER_MODEL; print("[+] ChatGPT reloaded.")

                elif cmd.startswith("look at this:"):
                    target = user_input[len("look at this:"):].strip()
                    status = ingest_file_to_companion(target)
                    print(status)
                    append_transcript("System", f"Ingested File: {status}")
                else:
                    if programmer_mode_enabled and active_programmer_project:
                        state=_oc_prog_session(active_programmer_project)
                        if state.get("status")=="running":
                            append_transcript("User (PROG bound)",user_input)
                            execute_prompt(user_input,programmer_project=active_programmer_project)
                            continue
                        print(f"[PROGRAMMER/PROG] Project {active_programmer_project} is {state.get('status')}. Use prog resume {active_programmer_project} for project-directed model work.")
                        continue
                    if developer_flow_paused:
                        print("[PROGRAMMER/PROG] Developer freeze active. No autonomous model/chat flow started. Use PROG or GO.")
                        continue
                    append_transcript("User", user_input)
                    execute_prompt(user_input)

            except KeyboardInterrupt: break

        # Restore real stdout and reset terminal scroll region on exit
        sys.stdout = _real_stdout
        with ui_lock:
            _real_stdout.write("\033[r\033[2J\033[1;1H")
            _real_stdout.flush()
        print("Exiting orchestrator. Terminal margins reset.")

    if __name__ == "__main__":
        chat_loop()
# If execution reaches here via an unhandled crash:
except Exception as e:
    print("\n\033[1;31m[!] CLOUD ORCHESTRATOR FATAL CRASH\033[0m")
    traceback.print_exc()
    input("\n[Press Enter to exit]")

