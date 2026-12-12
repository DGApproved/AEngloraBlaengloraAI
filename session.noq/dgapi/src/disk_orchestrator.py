import os
import re
import shutil
import signal
import subprocess
import sys
import time
import hashlib
import random
from datetime import datetime
from pathlib import Path

# --- CACHE & ARCHIVE PATHWAYS ---
SESSION_ROOT = Path("session.noq")
DGAPI_ROOT = SESSION_ROOT / "dgapi"
L3_CPU_DIR = DGAPI_ROOT / "cpu"
L2_NPU_DIR = DGAPI_ROOT / "npu"
L1_GPU_DIR = DGAPI_ROOT / "gpu"
ARCHIVE_DIR = DGAPI_ROOT / "archive"
PID_FILE = DGAPI_ROOT / "registersimulator.pid"

# --- ADMINISTRATION PATHWAYS ---
# disk_orchestrator is a deterministic file sequencer when idle and the library's
# resident administrator when its daemon is online. The administrator supplies
# service-side capability the two TRAINING models do not have by default, so the
# local model can be exercised as a persistent evolving entity without being
# converted to GGUF first. Conversion is for sharing a version, not for testing
# one. See the generated orchestrator_admin.txt map.
SYSTEM_DIR = DGAPI_ROOT / "system"
OVERFLOW_DIR = DGAPI_ROOT / "overflow"          # unresolved intake, drained over loops
QUESTIONS_PATH = OVERFLOW_DIR / "questions.txt"  # what the librarian cannot resolve alone
STANDING_TASKS = SYSTEM_DIR / "standing_tasks.txt"   # ongoing user-formed work
PENDING_WRITES = SYSTEM_DIR / "pending_external_writes.txt"
ADMIN_LEDGER = L1_GPU_DIR / "administration.txt"     # observations and corrections
RAW_HOLD_DIR = ARCHIVE_DIR / "raw_hold"          # delegated raw/binary custody

# External dgapi — the book drop, a sibling of session.noq and the one sanctioned
# boundary port. The administrator watches it but does not treat it as the world.
EXT_DGAPI_DIR = Path(os.environ.get(
    "AITECH_EXT_DGAPI_DIR",
    str(SESSION_ROOT.resolve().parent / "dgapi"),
))

def initialize_cache():
    for cache_dir in [L3_CPU_DIR, L2_NPU_DIR, L1_GPU_DIR, ARCHIVE_DIR,
                      SYSTEM_DIR, OVERFLOW_DIR, RAW_HOLD_DIR]:
        cache_dir.mkdir(parents=True, exist_ok=True)

# --- NPU EVALUATION (OLD VERSION MECHANICS) ---

def evaluate_files(npu_dir: Path):
    """
    Evaluates L2 Cache (NPU) for typographic mass, applies 212-character PRNG 
    mutations to break deep-clone deadlocks, and sequences the predictions ledger.
    Trips the L3 Cache (CPU) clutch if 5+ identical files are detected.
    """
    files = [f for f in npu_dir.iterdir() if f.is_file()]
    if not files:
        return False

    evaluated = []
    content_hashes = {}
    deep_clone_count = 0

    for f in files:
        try:
            content = f.read_text(encoding="utf-8", errors="ignore")
            mass = len(content)
            latency = mass * 0.0015  # Proxy for hardware IO latency
            
            file_hash = hashlib.md5(content.encode()).hexdigest()
            
            # Deep-clone deadlock resolution
            if file_hash in content_hashes:
                deep_clone_count += 1
                if mass > 212:
                    # Apply 212-character PRNG mutation to break the identical loop
                    mutation_point = random.randint(0, mass - 212)
                    prng_string = (f"[PRNG_MUTATION:{file_hash[:8]}]" * 10)[:212]
                    mutated_content = content[:mutation_point] + prng_string + content[mutation_point+212:]
                    f.write_text(mutated_content, encoding="utf-8")
                    if not is_daemon_running():
                        print(f"    [!] Deep-clone detected: {f.name}. Applied 212-char PRNG mutation.")
            else:
                content_hashes[file_hash] = True
                
            evaluated.append({
                "name": f.name,
                "mass": mass,
                "latency": latency,
                "hash": file_hash
            })
        except Exception:
            continue

    # Exploit Trip: Engage the CPU Clutch
    if deep_clone_count >= 5:
        clutch_file = L3_CPU_DIR / "kqkkqq.txt"
        clutch_file.write_text("[axed]\nCRITICAL: Deep-clone deadlock limit (5+) exceeded. System IO halted.", encoding="utf-8")
        if not is_daemon_running():
            print("    \033[0;31m[!] EXPLOIT TRIP: 5+ clones detected. L3 Clutch [axed] engaged.\033[0m")
        return False

    # Sequence deterministically by typographic mass (descending)
    evaluated.sort(key=lambda x: (-x['mass'], x['name']))

    # Write L1 (GPU) predictions.txt ledger
    ledger = L1_GPU_DIR / "predictions.txt"
    ledger_lines = ["[ 1/2 TOKEN INSTRUCTION LEDGER ]"]
    for idx, item in enumerate(evaluated):
        ledger_lines.append(f"{idx+1}. {item['name']} | Typographic Mass: {item['mass']} | Latency: {item['latency']:.4f}s")
        
    ledger.write_text("\n".join(ledger_lines), encoding="utf-8")
    
    if not is_daemon_running():
        print(f"    [+] Evaluated {len(evaluated)} files. Ledger sequenced to L1.")
    return True


# --- ADMINISTRATIVE PASSES (mini admin duties) ---

# The administrator's authority is operational, not semantic: it decides WHEN and
# IN WHAT ORDER material is handled, and it reports what looks wrong. What the
# material MEANS stays the librarian's work. Every pass below is deterministic —
# computed from measurable file properties, never generated — which is precisely
# why it can be trusted to arbitrate between the two engines.

# Fixed catalog contracts. Contents are rewritable; these NAMES are addresses that
# maps, schema routing and mnemonic references resolve against. gentext/ is the
# under-development room and is deliberately excluded: its shelf names are not yet
# determined and may change freely.
CATALOG_DOMAINS = ("alphabet", "num", "hex", "hexabet", "memory")


def _admin_note(rows, kind, detail):
    rows.append(f"[{kind}] {detail}")


def survey_overflow():
    """Re-present unresolved intake so later loops can drain it.

    Overflow is a work queue, not an archive. A fragment that has been sitting
    unresolved across many loops is a candidate question for the user rather than
    something to keep silently re-reading.
    """
    if not OVERFLOW_DIR.is_dir():
        return [], 0
    rows, total = [], 0
    now = time.time()
    for f in sorted(OVERFLOW_DIR.glob("*.unresolved.txt")):
        try:
            body = f.read_text(encoding="utf-8", errors="ignore")
        except OSError:
            continue
        # Count passage rows only — the block header also carries the word.
        passages = len(re.findall(r"^\[PASSAGE .*UNRESOLVED\s*$", body, re.M))
        total += passages
        age_days = (now - f.stat().st_mtime) / 86400.0
        if passages and age_days > 3:
            _admin_note(rows, "STALE_OVERFLOW",
                        f"{f.name} | {passages} passage(s) unresolved for {age_days:.1f}d "
                        f"| candidate for a user question")
        elif passages:
            _admin_note(rows, "OVERFLOW",
                        f"{f.name} | {passages} passage(s) awaiting interpretation")
    return rows, total


def survey_catalog():
    """Check the library against its own architectural rules.

    Reports drift; does not correct it. Silent restructuring would make the
    library unpredictable to the person who uses it.
    """
    rows = []
    data_root = SESSION_ROOT / "data"
    if not data_root.is_dir():
        return rows
    for domain in CATALOG_DOMAINS:
        d = data_root / domain
        if not d.is_dir():
            _admin_note(rows, "MISSING_SHELF", f"data/{domain} is absent from the catalog")
            continue
        empty = [f.name for f in d.glob("*.txt") if f.stat().st_size == 0]
        if empty:
            _admin_note(rows, "EMPTY_SHELF",
                        f"data/{domain}: {', '.join(sorted(empty)[:6])} "
                        f"built but never filled")
    gentext = DGAPI_ROOT / "gentext"
    if gentext.is_dir():
        n = len(list(gentext.glob("*.txt")))
        if n:
            _admin_note(rows, "UNDER_DEVELOPMENT",
                        f"gentext/ holds {n} shelf/shelves with names still undetermined")
    return rows


def survey_book_drop():
    """Watch the external book drop without treating it as the world."""
    rows = []
    try:
        if not EXT_DGAPI_DIR.is_dir():
            return rows
    except OSError:
        return rows
    for sub in ("books", "images", "audio", "video"):     # the four main media types
        d = EXT_DGAPI_DIR / sub
        if not d.is_dir():
            continue
        waiting = [f for f in d.iterdir() if f.is_file()]
        if waiting:
            _admin_note(rows, "BOOK_DROP",
                        f"{sub}/: {len(waiting)} item(s) awaiting absorption")
    return rows


def survey_pending_writes():
    """Surface boundary crossings that were refused for want of a user."""
    rows = []
    if not PENDING_WRITES.is_file():
        return rows
    try:
        entries = [l for l in PENDING_WRITES.read_text(encoding="utf-8",
                                                       errors="ignore").splitlines() if l.strip()]
    except OSError:
        return rows
    for line in entries[-10:]:
        _admin_note(rows, "PENDING_BOUNDARY_WRITE", line.strip())
    if entries:
        _admin_note(rows, "PENDING_BOUNDARY_WRITE",
                    f"{len(entries)} request(s) total awaiting user approval")
    return rows


def run_standing_tasks():
    """Advance ongoing work the user asked to have formed.

    Standing tasks are the administrator making up for capability a training model
    does not have: work that persists across processing loops instead of being
    answered once. Each line is `NAME | KIND | TARGET | NOTE`. Recognised kinds are
    deterministic measurements over a target file, so a task can run unattended
    without inventing anything.
    """
    if not STANDING_TASKS.is_file():
        return []
    rows = []
    try:
        lines = STANDING_TASKS.read_text(encoding="utf-8", errors="ignore").splitlines()
    except OSError:
        return rows
    for raw in lines:
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        parts = [p.strip() for p in line.split("|")]
        if len(parts) < 3:
            continue
        name, kind, target = parts[0], parts[1].lower(), parts[2]
        tpath = Path(target)
        if not tpath.is_absolute():
            tpath = SESSION_ROOT / target
        if not tpath.is_file():
            _admin_note(rows, "STANDING_TASK", f"{name}: target not found ({target})")
            continue
        try:
            body = tpath.read_text(encoding="utf-8", errors="ignore")
        except OSError:
            continue
        if kind == "mass":
            _admin_note(rows, "STANDING_TASK",
                        f"{name}: typographic mass of {tpath.name} = {len(body)}")
        elif kind == "growth":
            prev_key = f"__growth__{tpath.name}"
            prev = _admin_state_get(prev_key)
            now_mass = len(body)
            delta = "n/a" if prev is None else f"{now_mass - prev:+d}"
            _admin_state_set(prev_key, now_mass)
            _admin_note(rows, "STANDING_TASK",
                        f"{name}: {tpath.name} mass={now_mass} delta_since_last_loop={delta}")
        elif kind == "count":
            needle = parts[3] if len(parts) > 3 else ""
            if needle:
                _admin_note(rows, "STANDING_TASK",
                            f"{name}: '{needle}' occurs {body.count(needle)} time(s) in {tpath.name}")
        elif kind == "lines":
            _admin_note(rows, "STANDING_TASK",
                        f"{name}: {tpath.name} has {body.count(chr(10)) + 1} line(s)")
        else:
            _admin_note(rows, "STANDING_TASK", f"{name}: unrecognised kind '{kind}'")
    return rows


def _admin_state_path():
    return SYSTEM_DIR / "admin_state.txt"


def _admin_state_get(key):
    path = _admin_state_path()
    if not path.is_file():
        return None
    for line in path.read_text(encoding="utf-8", errors="ignore").splitlines():
        if line.startswith(key + "="):
            try:
                return int(line.split("=", 1)[1])
            except ValueError:
                return None
    return None


def _admin_state_set(key, value):
    path = _admin_state_path()
    lines = []
    if path.is_file():
        lines = [l for l in path.read_text(encoding="utf-8", errors="ignore").splitlines()
                 if not l.startswith(key + "=")]
    lines.append(f"{key}={value}")
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    except OSError:
        pass


WEIGHTS_LEDGER = SESSION_ROOT / "data" / "memory" / "weights.txt"


def survey_flock():
    """Report how much of the ledger has been sheared. Read-only by design.

    Weights grow like a sheep's hair and are trimmed when an entry settles: its
    creation date is replaced by <computed>. The engines own the ledger and do
    the trimming inside their own atomic saves, so the administrator counts the
    flock and reports it rather than writing here and racing them.
    """
    rows = []
    if not WEIGHTS_LEDGER.is_file():
        return rows
    section = None
    tracked = sheared = 0
    total = runs = None
    try:
        for raw in WEIGHTS_LEDGER.read_text(encoding="utf-8", errors="ignore").splitlines():
            line = raw.strip()
            if not line or line.startswith("#"):
                continue
            if line.startswith("[") and line.endswith("]"):
                section = line[1:-1]
                continue
            if "\t" not in line:
                continue
            key, value = line.split("\t", 1)
            value = value.strip()
            if section == "@borndate":
                tracked += 1
                if value == "<computed>":
                    sheared += 1
            elif section == "@computations":
                if key == "total":
                    total = value
                elif key == "runs":
                    runs = value
    except OSError:
        return rows
    if total is not None:
        _admin_note(rows, "COMPUTATIONS",
                    f"{total} total across {runs or '?'} program initialization(s)")
    if tracked:
        _admin_note(rows, "FLOCK",
                    f"{sheared}/{tracked} tracked key(s) sheared to <computed>; "
                    f"{tracked - sheared} still growing")
    return rows


def administration_pass():
    """One full administrative round. Writes the administration ledger."""
    rows = []
    overflow_rows, overflow_total = survey_overflow()
    rows += overflow_rows
    rows += survey_catalog()
    rows += survey_book_drop()
    rows += survey_pending_writes()
    rows += survey_flock()
    rows += run_standing_tasks()

    header = [
        "[ LIBRARY ADMINISTRATION LEDGER ]",
        f"pass: {datetime.now().isoformat(timespec='seconds')}",
        f"unresolved overflow passages: {overflow_total}",
        "authority: sequencing, routing and holds only — meaning stays with the librarian",
        "",
    ]
    try:
        ADMIN_LEDGER.parent.mkdir(parents=True, exist_ok=True)
        ADMIN_LEDGER.write_text("\n".join(header + (rows or ["[CLEAR] nothing to report"])) + "\n",
                                encoding="utf-8")
    except OSError:
        pass
    return rows


def hold_raw_asset(src_path: Path, reason="delegated from intake"):
    """Take custody of raw or binary material the intake policy will not retain.

    Intake absorbs meaning and does not keep the work whole. When raw custody is
    genuinely needed, it is delegated here: held under the administrator's archive
    discipline, inside the world, with provenance, and never mixed into the
    knowledge bases.
    """
    try:
        RAW_HOLD_DIR.mkdir(parents=True, exist_ok=True)
        stamp = int(time.time())
        dest = RAW_HOLD_DIR / f"{src_path.stem}_{stamp}{src_path.suffix}"
        shutil.copy2(str(src_path), str(dest))
        manifest = RAW_HOLD_DIR / "manifest.txt"
        with open(manifest, "a", encoding="utf-8") as fh:
            fh.write(f"{stamp} | {dest.name} | {src_path} | {reason}\n")
        return dest
    except OSError:
        return None


# --- TRASH & ARCHIVE MANAGEMENT UTILITIES ---

def move_to_os_trash(target_path: Path) -> bool:
    target_path = target_path.resolve()
    try:
        import send2trash
        send2trash.send2trash(str(target_path))
        return True
    except ImportError:
        pass
    if sys.platform == "darwin":
        mac_trash = Path.home() / ".Trash"
        if mac_trash.exists():
            dest = mac_trash / target_path.name
            if dest.exists():
                dest = mac_trash / f"{target_path.name}_{int(time.time())}"
            shutil.move(str(target_path), str(dest))
            return True
    if sys.platform.startswith("linux"):
        try:
            subprocess.run(["gio", "trash", str(target_path)], check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            return True
        except (subprocess.SubprocessError, FileNotFoundError):
            pass
        xdg_trash = Path.home() / ".local/share/Trash/files"
        xdg_trash.mkdir(parents=True, exist_ok=True)
        dest = xdg_trash / target_path.name
        if dest.exists():
            dest = xdg_trash / f"{target_path.name}_{int(time.time())}"
        shutil.move(str(target_path), str(dest))
        return True
    return False

def get_session_files():
    valid_files = []
    if not SESSION_ROOT.exists():
        return valid_files
    exclude_dirs = {L3_CPU_DIR.resolve(), L2_NPU_DIR.resolve(), L1_GPU_DIR.resolve(), ARCHIVE_DIR.resolve()}
    for root, dirs, files in os.walk(SESSION_ROOT):
        root_path = Path(root).resolve()
        dirs[:] = [d for d in dirs if (root_path / d) not in exclude_dirs]
        for file in files:
            if file.endswith((".txt", ".xtx")):
                valid_files.append(Path(root) / file)
    return valid_files

def encode_archive_name(file_path: Path, root_dir: Path) -> str:
    rel_parent = file_path.relative_to(root_dir).parent
    safe_parent = str(rel_parent).replace(os.sep, "++").replace("/", "++")
    return f"{file_path.name}({safe_parent})"

def decode_archive_name(archived_filename: str):
    match = re.match(r"^(.*)\(([^()]+)\)$", archived_filename)
    if not match: return archived_filename, Path(".")
    orig_name, safe_parent = match.groups()
    if safe_parent == ".": return orig_name, Path(".")
    rel_parent = Path(safe_parent.replace("++", "/"))
    return orig_name, rel_parent

def archive_active_session(action_verb="Archiving"):
    files = get_session_files()
    if not files:
        print("[-] No valid .txt or .xtx files found in session.noq to archive.")
        return None
    timestamp = datetime.now().strftime("%Y-%m-%d_%H-%M-%S")
    target_dir = ARCHIVE_DIR / timestamp
    target_dir.mkdir(parents=True, exist_ok=True)
    print(f"\n[*] {action_verb} active session to: archive/{timestamp}")
    for file_path in files:
        encoded_name = encode_archive_name(file_path, SESSION_ROOT)
        dest_path = target_dir / encoded_name
        shutil.move(str(file_path), str(dest_path))
        print(f"    Archived -> {encoded_name}")
    print(f"\033[0;32m[✓] Session successfully packed into {timestamp}\033[0m")
    return target_dir

def list_archive_directories():
    ARCHIVE_DIR.mkdir(parents=True, exist_ok=True)
    archives = [d for d in ARCHIVE_DIR.iterdir() if d.is_dir()]
    archives.sort(key=lambda p: p.name, reverse=True)
    return archives

def restore_archive():
    archives = list_archive_directories()
    if not archives:
        print("\n[-] No backups found in the archive directory.")
        return
    print("\n\033[1;36m=== AVAILABLE ARCHIVE SNAPSHOTS ===\033[0m")
    for idx, arch in enumerate(archives):
        item_count = sum(1 for _ in arch.iterdir() if _.is_file())
        print(f"  [{idx + 1}] {arch.name} ({item_count} files)")
    try:
        choice = input("\nSelect archive number to restore (or press Enter to cancel): ").strip()
        if not choice: return
        idx = int(choice) - 1
        if idx < 0 or idx >= len(archives):
            print("[!] Invalid index selected.")
            return
    except ValueError:
        print("[!] Input must be a valid number.")
        return
    selected_archive = archives[idx]
    print("\n[*] Initiating safety backup of current session state...")
    archive_active_session(action_verb="Auto-saving current session")
    print(f"\n[*] Restoring snapshot: {selected_archive.name}...")
    for encoded_file in selected_archive.iterdir():
        if not encoded_file.is_file(): continue
        orig_name, rel_parent = decode_archive_name(encoded_file.name)
        dest_dir = SESSION_ROOT / rel_parent
        dest_dir.mkdir(parents=True, exist_ok=True)
        shutil.copy2(str(encoded_file), str(dest_dir / orig_name))
        print(f"    Restored <- {rel_parent}/{orig_name}")
    print(f"\033[0;32m[✓] Restore complete. Architecture synchronized to {selected_archive.name}.\033[0m")

def delete_archive_snapshot():
    archives = list_archive_directories()
    if not archives:
        print("\n[-] No backups found to delete.")
        return
    print("\n\033[1;31m=== DELETE ARCHIVE SNAPSHOT (MOVES TO OS TRASH) ===\033[0m")
    for idx, arch in enumerate(archives):
        print(f"  [{idx + 1}] {arch.name}")
    try:
        choice = input("\nSelect archive number to dispatch to Trash (or Enter to cancel): ").strip()
        if not choice: return
        idx = int(choice) - 1
        if idx < 0 or idx >= len(archives):
            print("[!] Invalid index selected.")
            return
    except ValueError:
        print("[!] Input must be a valid number.")
        return
    target_archive = archives[idx]
    confirm = input(f"Move '{target_archive.name}' to system trash? (y/N): ").strip().lower()
    if confirm == 'y':
        success = move_to_os_trash(target_archive)
        if success:
            print(f"\033[0;32m[✓] Successfully moved {target_archive.name} to system Trash.\033[0m")
        else:
            print(f"\033[0;31m[!] Failed to route to system Trash. Snapshot preserved.\033[0m")

# --- DETACHED DAEMON PROCESS ---

def is_daemon_running():
    if not PID_FILE.exists():
        return False
    try:
        pid = int(PID_FILE.read_text().strip())
        os.kill(pid, 0)
        return True
    except (OSError, ValueError):
        PID_FILE.unlink(missing_ok=True)
        return False

def run_daemon_loop():
    PID_FILE.write_text(str(os.getpid()))
    initialize_cache()
    try:
        while True:
            # Check L3 clutch state before executing
            clutch_file = L3_CPU_DIR / "kqkkqq.txt"
            is_halted = False
            if clutch_file.exists():
                if "[axed]" in clutch_file.read_text(encoding="utf-8"):
                    is_halted = True
                    
            if not is_halted:
                evaluate_files(L2_NPU_DIR)
                # The administrator is on duty whenever the daemon is: sequencing
                # is only half the job. The clutch halts both, because a library
                # that has tripped its own brake should not be reorganised either.
                try:
                    administration_pass()
                except Exception:
                    pass

            time.sleep(5)
    except KeyboardInterrupt:
        pass
    finally:
        PID_FILE.unlink(missing_ok=True)

def start_daemon():
    if is_daemon_running():
        print("\n[!] registersimulator daemon is already running.")
        return
    subprocess.Popen([sys.executable, __file__, '--daemon'], start_new_session=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    time.sleep(0.5)
    print("\n\033[0;32m[✓] registersimulator daemon started in the background.\033[0m")

def stop_daemon():
    if is_daemon_running():
        pid = int(PID_FILE.read_text().strip())
        try:
            os.kill(pid, signal.SIGTERM)
            PID_FILE.unlink(missing_ok=True)
            print("\n\033[0;32m[✓] registersimulator daemon stopped.\033[0m")
        except OSError:
            print("\n[-] Failed to stop daemon or it was already terminated.")
    else:
        print("\n[-] Daemon is not currently running.")

# --- DUAL-COLUMN CONSOLE INTERFACE ---

def print_menu():
    daemon_status = "\033[0;32m[RUNNING]\033[0m" if is_daemon_running() else "\033[0;31m[STOPPED]\033[0m"
    print("\n\033[1;36m" + "="*80)
    print("  💿 DETERMINISTIC DISK ORCHESTRATOR & CACHE CONTROLLER (1s2)")
    print("="*80 + "\033[0m")
    print("  \033[1;33m[ DAEMON & CACHE CONTROLS ]\033[0m            \033[1;35m[ ARCHIVE & BACKUP MANAGEMENT ]\033[0m")
    print(f"  \033[1m0s1\033[0m - Start daemon {daemon_status}       \033[1m1s1\033[0m - Backup active session")
    print("  \033[1m0s2\033[0m - Stop daemon                        \033[1m1s2\033[0m - List archive snapshots")
    print("  \033[1m0s3\033[0m - Scan (Manual L2 evaluate)          \033[1m1s3\033[0m - Restore snapshot (auto-saves)")
    print("  \033[1m0s4\033[0m - Queue (View L1 ledger)             \033[1m1s4\033[0m - Delete snapshot to OS Trash")
    print("  \033[1m0s5\033[0m - Clutch (Check L3 state)")
    print("  \033[1m0s6\033[0m - Reset (Clear L3 axed)")
    print("  \033[1m0s7\033[0m - Cache (Verify integrity)")
    print("  \033[1m0s8\033[0m - Admin (Run administration pass)")
    print("  \033[1m0s9\033[0m - Report (View administration ledger)")
    print("\n  \033[1mexit\033[0m - Return to main menu (Daemon persists in background)")
    print("\033[1;36m" + "="*80 + "\033[0m")

if __name__ == "__main__":
    if len(sys.argv) > 1 and sys.argv[1] == '--daemon':
        run_daemon_loop()
        sys.exit(0)

    initialize_cache()
    
    while True:
        print_menu()
        try:
            cmd = input("\033[1;32m[DiskOrchestrator] > \033[0m").strip().lower()
        except (EOFError, KeyboardInterrupt):
            break
            
        if cmd in ['exit', 'quit']:
            break
            
        elif cmd == '0s1':
            start_daemon()
            
        elif cmd == '0s2':
            stop_daemon()
            
        elif cmd == '0s3':
            initialize_cache()
            print("\n[*] Scanning L2 (NPU) for unsequenced data...")
            evaluate_files(L2_NPU_DIR) 
            
        elif cmd == '0s4':
            initialize_cache()
            ledger_path = L1_GPU_DIR / "predictions.txt"
            if ledger_path.exists():
                print("\n" + ledger_path.read_text(encoding="utf-8").strip())
            else:
                print("\n[-] L1 Cache ledger empty. Run '0s3' or '0s1' first.")
                
        elif cmd == '0s8':
            initialize_cache()
            print("\n[*] Running administration pass...")
            rows = administration_pass()
            if rows:
                for r in rows:
                    print(f"    {r}")
            else:
                print("    [CLEAR] nothing to report")

        elif cmd == '0s9':
            initialize_cache()
            if ADMIN_LEDGER.exists():
                print("\n" + ADMIN_LEDGER.read_text(encoding="utf-8").strip())
            else:
                print("\n[-] No administration ledger yet. Run '0s8' or start the daemon.")

        elif cmd == '0s5':
            initialize_cache()
            cpu_ledger = L3_CPU_DIR / "kqkkqq.txt"
            if cpu_ledger.exists():
                content = cpu_ledger.read_text(encoding="utf-8").strip()
                if "[axed]" in content:
                    print(f"\n\033[0;31m[!] L3 CLUTCH ENGAGED (SYSTEM HALTED)\033[0m\n{content}")
                else:
                    print(f"\n\033[0;32m[✓] L3 CLUTCH CLEAR (NOMINAL)\033[0m\n{content}")
            else:
                print("\n[✓] L3 Cache clutch file is empty/nominal.")
                
        elif cmd == '0s6':
            initialize_cache()
            cpu_ledger = L3_CPU_DIR / "kqkkqq.txt"
            if cpu_ledger.exists():
                os.remove(cpu_ledger)
                print("\n\033[0;32m[+] L3 Clutch reset. [axed] flags cleared. System IO restored.\033[0m")
            else:
                print("\n[-] L3 Clutch is already clear.")
                
        elif cmd == '0s7':
            initialize_cache()
            print("\n[*] Verifying Portable Directory Architecture...")
            for name, path in [("L1 (GPU)", L1_GPU_DIR), ("L2 (NPU)", L2_NPU_DIR), ("L3 (CPU)", L3_CPU_DIR), ("Archive", ARCHIVE_DIR)]:
                status = "\033[0;32mOK\033[0m" if path.exists() else "\033[0;31mMISSING\033[0m"
                print(f"    {name.ljust(10)} -> {path} [{status}]")
            print("\n[+] USB portability integrity confirmed.")
                
        elif cmd == '1s1':
            archive_active_session()

        elif cmd == '1s2':
            archives = list_archive_directories()
            if not archives:
                print("\n[-] Archive directory is currently empty.")
            else:
                print("\n\033[1;36m=== TIMESTAMPED ARCHIVES ===\033[0m")
                for idx, arch in enumerate(archives):
                    file_count = sum(1 for _ in arch.iterdir() if _.is_file())
                    print(f"  [{idx + 1}] {arch.name} ({file_count} files)")

        elif cmd == '1s3':
            restore_archive()

        elif cmd == '1s4':
            delete_archive_snapshot()
                
        elif cmd:
            print("\n[!] Unknown command.")

