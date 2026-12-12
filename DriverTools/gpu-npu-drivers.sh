#!/usr/bin/env bash
# =============================================================================
#  gpu-npu-drivers.sh  -  Detect, select, install, and recover GPU / NPU drivers
#                         on Debian/Ubuntu-family systems, including custom kernels
#
#  Detects (via lspci):
#    NVIDIA GPUs  -> Enumerate distro-supported choices, kernel-fit information,
#                    current driver, and a manual/local-package path
#    AMD GPUs     -> firmware, Mesa (OpenGL/Vulkan/video), ROCm info tools
#    Intel GPUs   -> firmware, Mesa, media driver, OpenCL compute runtime
#    Intel NPUs   -> Intel's NPU user-space driver (latest GitHub release)
#    AMD NPUs     -> AMD XDNA driver + XRT, compiled from source (optional,
#                    experimental; you are asked before it starts)
#
#  Usage:
#    ./gpu-npu-drivers.sh       Install. Safe to re-run: finished parts are
#                               skipped, and failed parts are retried.
#    ./gpu-npu-drivers.sh -u       Uninstall everything this script installed.
#    ./gpu-npu-drivers.sh --manual Install a local driver package directly.
#
#  Everything installed by the managed path is recorded in ~/.tmp/.driverlog.
#  Manual-driver experiments additionally create transaction restore points under
#  DriverTools/Backups. Human-readable change/revert logs are written to Downloads.
# =============================================================================
set -euo pipefail

LOG_DIR="$HOME/.tmp"
LOG="$LOG_DIR/.driverlog"
SRC_DIR="$LOG_DIR/driver-src"          # downloads and source builds
MOK_COPY="$LOG_DIR/driver-mok.pub"     # copy of the Secure Boot key we enrolled
ARCH="$(dpkg --print-architecture)"
ME="$(id -un)"
TOOL_DIR="$(cd "$(dirname "$(readlink -f "$0")")" && pwd -P)"
BACKUP_DIR="$TOOL_DIR/Backups"
USER_HOME="${HOME:-$(getent passwd "$ME" 2>/dev/null | cut -d: -f6)}"
DOWNLOADS_DIR="$USER_HOME/Downloads"
FLAG_DIR=""
FAILED=()

log()  { printf '\n\033[1;36m==> %s\033[0m\n' "$*"; }
info() { printf '    %s\n' "$*"; }
warn() { printf '\033[1;33m[!] %s\033[0m\n' "$*"; }
die()  { printf '\033[1;31m[x] %s\033[0m\n' "$*"; exit 1; }

usage() {
    cat <<EOF
Usage: $(basename "$0") [option]
  (none)       Detect GPUs/NPUs, show choices, and install drivers
  --manual     Select/install a local driver package (default: ~/Downloads)
  --restore    Restore a retained DriverTools/Backups driver restore point
  -u           Uninstall everything this script installed (uses $LOG)
  -h           Show this help
EOF
}

# =========================================================== install log ===
# Line formats:
#   TMPDIR <dir>      ~/.tmp was created by this script
#   APT <package>     apt package this script installed (incl. dependencies)
#   PATH <path>       file or folder in your home created by this script
#   SYSFILE <path>    system file created by this script (e.g. udev rule)
#   GROUP <group>     group your user was added to
#   REMOVED <package> your package that apt replaced (reinstalled on -u)
#   DONE <part> <how> finished component

init_log() {
    local created=0
    if [[ ! -d $LOG_DIR ]]; then mkdir -p "$LOG_DIR"; created=1; fi
    if [[ ! -f $LOG ]]; then
        echo "# GPU/NPU driver install log - used by 'gpu-npu-drivers.sh -u'. Do not edit." > "$LOG"
    fi
    if [[ $created == 1 ]]; then record "TMPDIR $LOG_DIR"; fi
}

record()    { grep -qxF -- "$*" "$LOG" 2>/dev/null || echo "$*" >> "$LOG"; }
get_state() { awk -v c="$1" '$1=="DONE" && $2==c {s=$3} END {print s}' "$LOG"; }
set_state() { sed -i "/^DONE $1 /d" "$LOG"; echo "DONE $1 $2" >> "$LOG"; }

flag()     { touch "$FLAG_DIR/$1"; }
has_flag() { [[ -e $FLAG_DIR/$1 ]]; }

# ================================================================== apt ===
apt_get()        { sudo DEBIAN_FRONTEND=noninteractive apt-get "$@"; }
is_installed()   { dpkg-query -W -f='${Status}' "$1" 2>/dev/null | grep -q 'install ok installed'; }
# Every package present on disk, including ones left half-configured by a failed install.
installed_list() { dpkg-query -W -f='${db:Status-Abbrev} ${Package}\n' 2>/dev/null | awk 'substr($1,2,1) !~ /[nc]/ {print $2}' | sort -u; }
is_present() {
    local s
    s=$(dpkg-query -W -f='${Status}' "$1" 2>/dev/null) || return 1
    s=${s##* }
    [[ $s != "not-installed" && $s != "config-files" ]]
}
pkg_available() {
    local c
    c=$(apt-cache policy "$1" 2>/dev/null | awk '/Candidate:/ {print $2; exit}')
    [[ -n $c && $c != "(none)" ]]
}

# Every package that appears between begin_track and end_track is logged,
# including dependencies and anything a vendor build script installs.
SNAP=""
begin_track() { SNAP=$(installed_list); }
end_track() {
    local p
    while read -r p; do
        if [[ -n $p ]]; then record "APT $p"; fi
    done < <(comm -13 <(echo "$SNAP") <(installed_list))
    while read -r p; do
        if [[ -n $p ]] && ! grep -qxF "APT $p" "$LOG"; then
            info "apt replaced your existing package '$p' (it will be restored on -u)"
            record "REMOVED $p"
        fi
    done < <(comm -23 <(echo "$SNAP") <(installed_list))
}

apt_install() {
    local missing=() p
    for p in "$@"; do is_installed "$p" || missing+=("$p"); done
    if (( ${#missing[@]} == 0 )); then info "Already installed: $*"; return 0; fi
    info "Installing: ${missing[*]}"
    # apt also fails when an UNRELATED package is broken (e.g. a failed NVIDIA
    # build), so check what actually got installed instead of trusting its exit code.
    apt_get install -y "${missing[@]}" || true
    local still=()
    for p in "${missing[@]}"; do is_installed "$p" || still+=("$p"); done
    if (( ${#still[@]} )); then warn "Not installed: ${still[*]}"; return 1; fi
}

# Like apt_install, but quietly skips packages your repositories don't offer.
apt_install_available() {
    local ok=() p
    for p in "$@"; do
        if is_installed "$p" || pkg_available "$p"; then ok+=("$p")
        else info "Not in your repositories, skipping: $p"; fi
    done
    if (( ${#ok[@]} > 0 )); then apt_install "${ok[@]}"; fi
}

# ========================================== manual driver transactions ===
# A manual-driver attempt can involve package upgrades, new repositories, keys,
# preferences, DKMS registrations, and diagnostic commands.  Before that path
# begins, keep a machine-readable restore point here rather than in /tmp so the
# user can inspect/reuse it later.
package_snapshot() {
    dpkg-query -W -f='${Package}\t${Version}\t${Status}\n' 2>/dev/null | sort
}

capture_apt_config() {
    local dest=$1 rel
    mkdir -p "$dest"
    : > "$dest/paths-present.txt"
    for rel in sources.list sources.list.d preferences preferences.d keyrings trusted.gpg trusted.gpg.d; do
        if sudo test -e "/etc/apt/$rel"; then
            echo "$rel" >> "$dest/paths-present.txt"
            sudo tar -C /etc/apt -cpf - "$rel" 2>/dev/null | tar -C "$dest" -xpf - 2>/dev/null || true
        fi
    done
}

create_driver_restore_point() {
    local tag=${1:-manual-driver} stamp dir
    stamp=$(date '+%Y%m%d_%H%M%S')
    dir="$BACKUP_DIR/${tag}-${stamp}"
    mkdir -p "$dir/before/apt"
    package_snapshot > "$dir/before/packages.tsv"
    apt-mark showmanual 2>/dev/null | sort > "$dir/before/manual.txt" || true
    apt-mark showauto 2>/dev/null | sort > "$dir/before/auto.txt" || true
    apt-mark showhold 2>/dev/null | sort > "$dir/before/holds.txt" || true
    capture_apt_config "$dir/before/apt"
    dkms status > "$dir/before/dkms-status.txt" 2>&1 || true
    lsmod > "$dir/before/modules.txt" 2>&1 || true
    {
        echo "created=$(date -Is)"
        echo "kernel=$(uname -r)"
        echo "tool=$(basename "$0")"
        echo "user=$ME"
    } > "$dir/manifest.txt"
    printf '%s\n' "$dir"
}

capture_transaction_after() {
    local dir=$1
    rm -rf "$dir/after"
    mkdir -p "$dir/after/apt"
    package_snapshot > "$dir/after/packages.tsv"
    apt-mark showmanual 2>/dev/null | sort > "$dir/after/manual.txt" || true
    apt-mark showauto 2>/dev/null | sort > "$dir/after/auto.txt" || true
    apt-mark showhold 2>/dev/null | sort > "$dir/after/holds.txt" || true
    capture_apt_config "$dir/after/apt"
    dkms status > "$dir/after/dkms-status.txt" 2>&1 || true
}

transaction_changed() {
    local dir=$1
    capture_transaction_after "$dir"
    ! cmp -s "$dir/before/packages.tsv" "$dir/after/packages.tsv" ||
    ! diff -qr "$dir/before/apt" "$dir/after/apt" >/dev/null 2>&1 ||
    ! cmp -s "$dir/before/holds.txt" "$dir/after/holds.txt" ||
    ! cmp -s "$dir/before/manual.txt" "$dir/after/manual.txt" ||
    ! cmp -s "$dir/before/auto.txt" "$dir/after/auto.txt"
}

write_transaction_review() {
    local dir=$1 selected=${2:-unknown} review stamp
    capture_transaction_after "$dir"
    mkdir -p "$DOWNLOADS_DIR"
    stamp=$(date '+%Y%m%d_%H%M%S')
    review="$DOWNLOADS_DIR/AutoKernel-Driver-Revert-$stamp.log"
    {
        echo "AutoKernel Driver Attempt / Revert Review"
        echo "=========================================="
        echo "Generated: $(date -Is)"
        echo "Restore point: $dir"
        echo "Selected package: $selected"
        echo "Running kernel: $(uname -r)"
        echo
        echo "PACKAGE CHANGES"
        echo "---------------"
        awk -F '\t' 'NR==FNR {v[$1]=$2; next} {cur[$1]=$2; if (!($1 in v)) print "+ installed  "$1" "$2; else if (v[$1] != $2) print "~ version    "$1"  "v[$1]" -> "$2} END {for (p in v) if (!(p in cur)) print "- removed    "p" "v[p]}' \
            "$dir/before/packages.tsv" "$dir/after/packages.tsv"
        echo
        echo "APT CONFIGURATION CHANGES"
        echo "-------------------------"
        diff -ruN "$dir/before/apt" "$dir/after/apt" 2>/dev/null || true
        echo
        echo "PACKAGE MARK CHANGES"
        echo "--------------------"
        echo "-- holds --"; diff -u "$dir/before/holds.txt" "$dir/after/holds.txt" 2>/dev/null || true
        echo "-- manual --"; diff -u "$dir/before/manual.txt" "$dir/after/manual.txt" 2>/dev/null || true
        echo "-- auto --"; diff -u "$dir/before/auto.txt" "$dir/after/auto.txt" 2>/dev/null || true
        echo
        echo "ROLLBACK RESULTS"
        echo "----------------"
        echo "Pending: rollback has not run yet."
    } > "$review"
    printf '%s\n' "$review"
}

restore_apt_config() {
    local dir=$1 rel
    info "Restoring APT sources, preferences, and keyring configuration"
    for rel in sources.list sources.list.d preferences preferences.d keyrings trusted.gpg trusted.gpg.d; do
        sudo rm -rf -- "/etc/apt/$rel"
    done
    while IFS= read -r rel; do
        [[ -n $rel && -e "$dir/before/apt/$rel" ]] || continue
        sudo tar -C "$dir/before/apt" -cpf - "$rel" 2>/dev/null | sudo tar -C /etc/apt -xpf - 2>/dev/null || true
    done < "$dir/before/apt/paths-present.txt"
}

restore_package_marks() {
    local dir=$1 cur=() desired=() p
    mapfile -t cur < <(apt-mark showhold 2>/dev/null || true)
    if (( ${#cur[@]} )); then sudo apt-mark unhold "${cur[@]}" >/dev/null 2>&1 || true; fi
    mapfile -t desired < "$dir/before/holds.txt"
    if (( ${#desired[@]} )); then sudo apt-mark hold "${desired[@]}" >/dev/null 2>&1 || true; fi

    mapfile -t desired < "$dir/before/manual.txt"
    if (( ${#desired[@]} )); then sudo apt-mark manual "${desired[@]}" >/dev/null 2>&1 || true; fi
    mapfile -t desired < "$dir/before/auto.txt"
    if (( ${#desired[@]} )); then sudo apt-mark auto "${desired[@]}" >/dev/null 2>&1 || true; fi
}

restore_package_state() {
    local dir=$1 review=$2 p v current before_file="$dir/before/packages.tsv"
    local restore_specs=() extra=()
    declare -A before=() now=()
    while IFS=$'\t' read -r p v _; do [[ -n $p ]] && before["$p"]="$v"; done < "$before_file"
    while IFS=$'\t' read -r p v _; do [[ -n $p ]] && now["$p"]="$v"; done < <(package_snapshot)

    for p in "${!before[@]}"; do
        if [[ ${now[$p]+x} != x || ${now[$p]} != "${before[$p]}" ]]; then
            restore_specs+=("$p=${before[$p]}")
        fi
    done
    for p in "${!now[@]}"; do
        [[ ${before[$p]+x} == x ]] || extra+=("$p")
    done

    if (( ${#restore_specs[@]} )); then
        info "Restoring previous package versions where available"
        if ! sudo DEBIAN_FRONTEND=noninteractive apt-get install -y --allow-downgrades "${restore_specs[@]}" 2>&1 | tee -a "$review"; then
            warn "Some previous package versions could not be restored automatically; see $review"
        fi
    fi
    if (( ${#extra[@]} )); then
        info "Removing packages that were not present at the restore point"
        if ! sudo DEBIAN_FRONTEND=noninteractive apt-get purge -y "${extra[@]}" 2>&1 | tee -a "$review"; then
            warn "Some newly added packages could not be removed automatically; see $review"
        fi
    fi
    sudo dpkg --configure -a 2>&1 | tee -a "$review" || true
}

revert_driver_transaction() {
    local dir=$1 review=$2
    {
        echo
        echo "ROLLBACK EXECUTION"
        echo "------------------"
        echo "Started: $(date -Is)"
    } >> "$review"
    restore_apt_config "$dir"
    sudo apt-get update 2>&1 | tee -a "$review" || true
    restore_package_state "$dir" "$review"
    restore_package_marks "$dir"
    if command -v update-initramfs >/dev/null 2>&1; then
        sudo update-initramfs -u -k "$(uname -r)" 2>&1 | tee -a "$review" || true
    fi
    {
        echo "Finished: $(date -Is)"
        echo "Restore data retained at: $dir"
    } >> "$review"
    info "Restore data retained at: $dir"
    info "Review log: $review"
}

kernel_package_classification() {
    local pkg=$1 deps
    deps=$(apt-cache depends "$pkg" 2>/dev/null || true)
    if grep -Eqi 'nvidia.*dkms|dkms.*nvidia' <<<"$deps"; then
        echo "current/custom kernel via DKMS (kernel build files required)"
    elif grep -Eqi 'linux-modules-nvidia' <<<"$deps"; then
        echo "distro prebuilt kernel module (matching distro kernel may be required)"
    else
        echo "package-managed; kernel fit will be verified during preflight"
    fi
}

ensure_running_kernel_build_ready() {
    local k="$(uname -r)" helper
    if [[ -e /lib/modules/$k/build && -f /lib/modules/$k/build/Makefile ]]; then
        info "Kernel build files available for $k"
        return 0
    fi
    if pkg_available "linux-headers-$k"; then
        apt_install "linux-headers-$k" && return 0
    fi
    helper="$TOOL_DIR/kernel-headers-setup.sh"
    if [[ -f $helper ]]; then
        warn "Kernel $k needs external-module build preparation."
        read -r -p "    Run the Tier 4 helper for this/custom kernels now? [Y/n] " answer
        [[ $answer =~ ^[Nn] ]] && return 1
        bash "$helper"
        [[ -e /lib/modules/$k/build && -f /lib/modules/$k/build/Makefile ]]
        return $?
    fi
    warn "No build files found for running kernel $k."
    return 1
}

restore_previous_backup() {
    local dirs=() d choice selected review safety label
    mkdir -p "$BACKUP_DIR" "$DOWNLOADS_DIR"
    while IFS= read -r d; do dirs+=("$d"); done < <(find "$BACKUP_DIR" -mindepth 1 -maxdepth 1 -type d -name '*-*' -print 2>/dev/null | sort -r)
    if (( ${#dirs[@]} == 0 )); then
        info "No retained driver restore points found in $BACKUP_DIR"
        return 0
    fi
    echo "Retained driver restore points:"
    for i in "${!dirs[@]}"; do
        label=$(basename "${dirs[$i]}")
        printf '    %d) %s' "$((i+1))" "$label"
        [[ -f ${dirs[$i]}/manifest.txt ]] && printf '  [%s]' "$(sed -n 's/^kernel=//p' "${dirs[$i]}/manifest.txt" | head -n1)"
        echo
    done
    echo "    Q) Cancel"
    read -r -p "Restore which backup? " choice
    [[ $choice =~ ^[Qq]$ ]] && return 0
    if ! [[ $choice =~ ^[0-9]+$ ]] || (( choice < 1 || choice > ${#dirs[@]} )); then
        warn "Invalid restore-point selection."
        return 1
    fi
    selected=${dirs[$((choice-1))]}
    [[ -f $selected/before/packages.tsv && -f $selected/before/apt/paths-present.txt ]] || {
        warn "That backup is incomplete and cannot be restored automatically: $selected"
        return 1
    }
    echo
    warn "This restores tracked package/APT configuration to the selected restore point."
    info "Selected: $selected"
    read -r -p "Continue? [y/N] " choice
    [[ $choice =~ ^[Yy]$ ]] || return 0

    # Make a new checkpoint of the current state before moving backward, so a
    # restore itself is reversible if the older configuration is undesirable.
    safety=$(create_driver_restore_point pre-restore)
    info "Current-state safety backup: $safety"
    review=$(write_transaction_review "$selected" "restore request")
    revert_driver_transaction "$selected" "$review"
    info "The state from immediately before this restore is retained at: $safety"
}

manual_driver_package() {
    local selected="" choice i pkgname restore review answer rc
    local files=()
    mkdir -p "$DOWNLOADS_DIR" "$BACKUP_DIR"
    mapfile -t files < <(find "$DOWNLOADS_DIR" -maxdepth 1 -type f \( -name '*.deb' -o -name '*.run' -o -name '*.ko' -o -name '*.tar.gz' -o -name '*.tar.xz' \) -printf '%f\n' 2>/dev/null | sort)

    log "Manual/local driver package"
    info "Default example/search location: $DOWNLOADS_DIR"
    if (( ${#files[@]} )); then
        echo
        for ((i=0; i<${#files[@]}; i++)); do printf '    %d) %s\n' "$((i+1))" "${files[$i]}"; done
        printf '    %d) Enter another path manually\n' "$(( ${#files[@]} + 1 ))"
        read -r -p "Select package: " choice
        if [[ $choice =~ ^[0-9]+$ ]] && (( choice >= 1 && choice <= ${#files[@]} )); then
            selected="$DOWNLOADS_DIR/${files[$((choice-1))]}"
        else
            read -e -r -p "Package path [$DOWNLOADS_DIR/]: " selected
            [[ -n $selected ]] || selected="$DOWNLOADS_DIR/"
        fi
    else
        info "No driver packages were found there."
        read -e -r -p "Enter package path [$DOWNLOADS_DIR/]: " selected
        [[ -n $selected ]] || selected="$DOWNLOADS_DIR/"
    fi
    selected=${selected/#\~/$USER_HOME}
    [[ -f $selected ]] || { warn "Not a file: $selected"; return 1; }

    case "$selected" in
        *.ko)
            info "A .ko is already a compiled kernel module; use Option 23 Tier 3 to insert it."
            return 1 ;;
        *.tar.gz|*.tar.xz|*.tgz)
            info "This is a source/archive package, not an APT package. Extract/build it manually or use the maintenance shell."
            ;;
        *.run)
            warn "Vendor .run installers bypass APT's dependency model. AutoKernel can still checkpoint APT/package state,"
            warn "but arbitrary files changed by the vendor installer may not be completely reversible."
            ;;
        *.deb)
            echo
            info "Package metadata:"
            dpkg-deb -f "$selected" Package Version Architecture Depends Pre-Depends Recommends 2>/dev/null | sed 's/^/      /' || true
            ;;
    esac

    restore=$(create_driver_restore_point manual-driver)
    info "Restore point created: $restore"
    echo "selected=$selected" >> "$restore/manifest.txt"

    while true; do
        rc=1
        case "$selected" in
            *.deb)
                pkgname=$(dpkg-deb -f "$selected" Package 2>/dev/null || true)
                info "Attempting installation with APT so repository dependencies can be satisfied."
                set +e
                sudo DEBIAN_FRONTEND=noninteractive apt-get install -y "$selected" 2>&1 | tee "$restore/last-install.log"
                rc=${PIPESTATUS[0]}
                set -e
                if (( rc == 0 )) && [[ -n $pkgname ]] && is_installed "$pkgname"; then rc=0; else rc=1; fi
                ;;
            *.run)
                chmod +x "$selected" 2>/dev/null || true
                set +e; sudo "$selected" 2>&1 | tee "$restore/last-install.log"; rc=${PIPESTATUS[0]}; set -e ;;
            *)
                warn "Use the maintenance shell to handle this package/archive."
                rc=1 ;;
        esac

        if (( rc == 0 )); then
            okmsg="Manual driver package installation completed."
            info "$okmsg"
            capture_transaction_after "$restore"
            # Record newly installed packages so Option 24 can later remove managed additions.
            while IFS=$'\t' read -r p _; do
                grep -q "^${p}"$'\t' "$restore/before/packages.tsv" || record "APT $p"
            done < "$restore/after/packages.tsv"
            info "Pre-install backup retained at: $restore"
            return 0
        fi

        warn "The selected driver/package did not install completely."
        if [[ -s $restore/last-install.log ]]; then
            info "Last installer output: $restore/last-install.log"
            grep -E 'Depends:|PreDepends:|but it is not installable|unmet dependencies|held broken|Conflicts:' "$restore/last-install.log" | tail -n 20 | sed 's/^/      /' || true
        fi
        echo
        read -r -p "Enter the driver maintenance shell to adjust sources/dependencies? [Y/n] " answer
        if [[ ! $answer =~ ^[Nn] ]]; then
            echo ""
            echo "AutoKernel Driver Maintenance Shell"
            echo "-----------------------------------"
            echo "Restore point : $restore"
            echo "Selected file : $selected"
            echo "Running kernel: $(uname -r)"
            echo "You may add/fix APT sources, install dependencies, inspect logs, etc."
            echo "Type 'exit' when finished to return to AutoKernel."
            sudo -E bash
        fi
        echo
        read -r -p "Retry this driver installation? [Y/n] " answer
        if [[ ! $answer =~ ^[Nn] ]]; then
            continue
        fi

        if transaction_changed "$restore"; then
            review=$(write_transaction_review "$restore" "$selected")
            echo
            warn "The incomplete attempt changed packages and/or APT configuration."
            info "A review log was saved before rollback at: $review"
            read -r -p "Revert the tracked changes to the pre-attempt configuration? [Y/n] " answer
            if [[ ! $answer =~ ^[Nn] ]]; then
                revert_driver_transaction "$restore" "$review"
            else
                info "Changes kept. Restore point remains at: $restore"
                info "Review log: $review"
            fi
        else
            info "No tracked package/APT changes were detected; nothing to revert."
            info "Restore point retained at: $restore"
        fi
        return 1
    done
}

# ======================================================= system changes ===
add_group() {
    local g=$1
    getent group "$g" >/dev/null || return 0
    if id -nG "$ME" | tr ' ' '\n' | grep -qx "$g"; then return 0; fi
    info "Adding $ME to the '$g' group"
    sudo usermod -aG "$g" "$ME"
    record "GROUP $g"
    flag relogin
}

write_sysfile() {
    local path=$1 content=$2
    if [[ -f $path && $(cat "$path") == "$content" ]]; then return 0; fi
    if [[ -e $path ]] && ! grep -qxF "SYSFILE $path" "$LOG"; then
        warn "$path already exists and wasn't created by this script; leaving it alone"
        return 0
    fi
    sudo mkdir -p "$(dirname "$path")"
    printf '%s\n' "$content" | sudo tee "$path" >/dev/null
    record "SYSFILE $path"
}

track_src() { mkdir -p "$1"; record "PATH $SRC_DIR"; }

# Prints download URLs of the latest GitHub release assets matching a regex.
gh_latest_assets() {
    curl -fsSL "https://api.github.com/repos/$1/releases/latest" | python3 -c '
import json, re, sys
pattern = re.compile(sys.argv[1])
for a in json.load(sys.stdin).get("assets", []):
    n = a["name"]
    if pattern.search(n) and not any(x in n for x in ("dbgsym", "devel", "-dev_")):
        print(a["browser_download_url"])' "$2"
}

download() { info "Downloading $(basename "$1")"; curl -fL --retry 3 -o "$2/$(basename "$1")" "$1"; }

# ============================================================ detection ===
HAS_NVIDIA=0; HAS_AMD=0; HAS_INTEL=0; HAS_INTEL_NPU=0; HAS_AMD_NPU=0
GPU_LINES=(); NPU_LINES=()

detect() {
    local l
    mapfile -t GPU_LINES < <(lspci -nn | grep -E '\[(0300|0302|0380)\]' || true)
    for l in "${GPU_LINES[@]}"; do
        case "$l" in
            *"[10de:"*) HAS_NVIDIA=1 ;;
            *"[1002:"*) HAS_AMD=1 ;;
            *"[8086:"*) HAS_INTEL=1 ;;
        esac
    done
    # Intel NPUs are PCI class 1200 (processing accelerator).
    # AMD NPUs (Ryzen AI / XDNA) are 1022:1502 (Phoenix, Hawk Point) and 1022:17f0 (Strix and newer).
    local intel_npu amd_npu
    intel_npu=$(lspci -nn -d 8086::1200 2>/dev/null || true)
    amd_npu=$( { lspci -nn -d 1022:1502; lspci -nn -d 1022:17f0; } 2>/dev/null || true)
    [[ -n $intel_npu ]] && HAS_INTEL_NPU=1 && NPU_LINES+=("$intel_npu")
    [[ -n $amd_npu ]]   && HAS_AMD_NPU=1   && NPU_LINES+=("$amd_npu")
    return 0
}

print_detection() {
    log "Detected hardware"
    local l
    if (( ${#GPU_LINES[@]} )); then for l in "${GPU_LINES[@]}"; do info "GPU: $l"; done
    else info "GPU: none found"; fi
    if (( ${#NPU_LINES[@]} )); then for l in "${NPU_LINES[@]}"; do info "NPU: $l"; done
    else info "NPU: none found"; fi
    info "Kernel: $(uname -r)    Secure Boot: $(secure_boot_on && echo on || echo off)"
}

secure_boot_on() {
    local f=/sys/firmware/efi/efivars/SecureBoot-8be4df61-93ca-11d2-aa0d-00e098032b8c
    [[ -r $f ]] || return 1
    [[ $(od -An -t u1 -j4 -N1 "$f" | tr -d ' ') == 1 ]]
}

# =========================================================== components ===
install_nvidia() {
    log "NVIDIA GPU driver selection"

    local current="" report="" recommended="" p choice selected="" answer
    local candidates=() seen=" "
    if command -v nvidia-smi >/dev/null 2>&1; then
        current=$(nvidia-smi --query-gpu=driver_version --format=csv,noheader 2>/dev/null | head -n1 || true)
    fi
    [[ -n $current ]] && info "Current working NVIDIA driver: $current"

    # Ubuntu-family systems can advertise several supported branches for one GPU.
    if command -v ubuntu-drivers >/dev/null 2>&1; then
        report=$(ubuntu-drivers devices 2>&1 || true)
        while read -r p; do
            [[ -n $p && $seen != *" $p "* ]] || continue
            candidates+=("$p"); seen+="$p "
        done < <(awk '/driver[[:space:]]*:/ {for(i=1;i<=NF;i++) if($i==":") {print $(i+1); break}}' <<<"$report")
        recommended=$(awk '/driver[[:space:]]*:/ && /recommended/ {for(i=1;i<=NF;i++) if($i==":") {print $(i+1); exit}}' <<<"$report")
    fi

    # Debian/LMDE recommendation.
    if command -v nvidia-detect >/dev/null 2>&1 || pkg_available nvidia-detect; then
        is_installed nvidia-detect || apt_install nvidia-detect || true
        if command -v nvidia-detect >/dev/null 2>&1; then
            report=$(nvidia-detect 2>&1 || true)
            p=$(awk '/recommended to install the/ {getline; print $1; exit}' <<<"$report")
            if [[ -n $p && $seen != *" $p "* ]]; then candidates+=("$p"); seen+="$p "; fi
            [[ -n $recommended ]] || recommended=$p
        fi
    fi

    echo
    info "Running kernel: $(uname -r)"
    if (( ${#candidates[@]} )); then
        echo "    Driver choices reported for this hardware by the OS driver tools:"
        for i in "${!candidates[@]}"; do
            p=${candidates[$i]}
            printf '    %d) %-34s %s%s\n' "$((i+1))" "$p" "$(kernel_package_classification "$p")" "$([[ $p == "$recommended" ]] && echo '  [recommended]' || true)"
        done
    else
        warn "No NVIDIA driver metapackages were discovered in the configured repositories."
    fi
    printf '    M) Manual/local driver package (default: %s)\n' "$DOWNLOADS_DIR"
    [[ -n $current ]] && echo "    K) Keep the currently working driver"
    echo "    Q) Return without changing the NVIDIA driver"
    read -r -p "Driver choice: " choice

    case "$choice" in
        [Mm]) manual_driver_package; return $? ;;
        [Kk]) [[ -n $current ]] && { info "Keeping current NVIDIA driver $current"; set_state nvidia "existing-$current"; return 0; } ;;
        [Qq]) info "NVIDIA driver unchanged."; return 0 ;;
        *)
            if [[ $choice =~ ^[0-9]+$ ]] && (( choice >= 1 && choice <= ${#candidates[@]} )); then
                selected=${candidates[$((choice-1))]}
            else
                warn "Invalid NVIDIA driver selection."
                return 1
            fi
            ;;
    esac

    info "Selected: $selected"
    info "Kernel path: $(kernel_package_classification "$selected")"
    apt_install dkms || true
    # DKMS-capable packages should work with custom kernels once Tier 4 has made
    # the running kernel buildable. Prebuilt-only packages are allowed, but APT's
    # dependency solver decides whether a matching distro kernel/module exists.
    if apt-cache depends "$selected" 2>/dev/null | grep -Eqi 'nvidia.*dkms|dkms.*nvidia'; then
        ensure_running_kernel_build_ready || {
            warn "The selected DKMS driver cannot yet build for $(uname -r)."
            return 1
        }
    fi
    apt_install_available firmware-misc-nonfree
    apt_install "$selected" || {
        warn "The selected NVIDIA package did not install completely."
        warn "You can re-run this selector and use the Manual/local package path to obtain"
        warn "a transaction backup plus maintenance-shell/retry/revert workflow."
        return 1
    }
    apt_install_available nvidia-smi
    set_state nvidia "$selected"
    flag reboot
}
install_amd_gpu() {
    log "AMD GPU support (the amdgpu kernel driver is built into the kernel)"
    if [[ -n $(get_state amdgpu) ]]; then info "Already installed, skipping"; return 0; fi
    apt_install_available firmware-amd-graphics libgl1-mesa-dri mesa-vulkan-drivers \
                          mesa-va-drivers vulkan-tools rocminfo
    add_group render
    add_group video
    set_state amdgpu installed
    flag reboot
}

install_intel_gpu() {
    log "Intel GPU support (the i915/xe kernel drivers are built into the kernel)"
    if [[ -n $(get_state intelgpu) ]]; then info "Already installed, skipping"; return 0; fi
    apt_install_available firmware-intel-graphics firmware-misc-nonfree libgl1-mesa-dri \
                          mesa-vulkan-drivers intel-media-va-driver-non-free vulkan-tools \
                          intel-opencl-icd clinfo
    add_group render
    add_group video
    set_state intelgpu installed
    flag reboot
}

install_intel_npu() {
    log "Intel NPU driver"
    if [[ -n $(get_state intelnpu) ]]; then info "Already installed, skipping"; return 0; fi
    if ! modinfo intel_vpu >/dev/null 2>&1; then
        warn "Kernel $(uname -r) has no intel_vpu module, so the NPU can't be used yet."
        return 1
    fi
    apt_install curl ca-certificates python3

    local d="$SRC_DIR/intel-npu" f urls=() debs=() u
    track_src "$d"
    rm -rf "${d:?}"/*

    # Intel publishes the NPU user-space driver only as Ubuntu 24.04 packages,
    # which install fine on Debian 13.
    mapfile -t urls < <(gh_latest_assets intel/linux-npu-driver 'ubuntu24\.?04.*\.(deb|tar\.gz)$')
    (( ${#urls[@]} )) || { warn "Couldn't find Intel NPU driver packages on GitHub"; return 1; }
    for u in "${urls[@]}"; do download "$u" "$d"; done
    for f in "$d"/*.tar.gz; do
        if [[ -e $f ]]; then tar -xzf "$f" -C "$d"; fi
    done

    # The oneAPI Level Zero loader the NPU driver plugs into.
    if ! is_installed libze1 && ! is_installed level-zero; then
        mapfile -t urls < <(gh_latest_assets oneapi-src/level-zero 'u24\.04_amd64\.deb$')
        for u in "${urls[@]}"; do download "$u" "$d"; done
    fi

    mapfile -t debs < <(find "$d" -name '*.deb' ! -name '*dbgsym*' | sort)
    (( ${#debs[@]} )) || { warn "No .deb packages found in the download"; return 1; }
    info "Installing: $(printf '%s ' "${debs[@]##*/}")"
    apt_get install -y "${debs[@]}"

    write_sysfile /etc/udev/rules.d/10-intel-vpu.rules \
        'SUBSYSTEM=="accel", KERNEL=="accel*", GROUP="render", MODE="0660"'
    sudo udevadm control --reload-rules || true
    add_group render
    set_state intelnpu installed
    flag reboot
}

install_amd_npu() {
    log "AMD NPU driver (XDNA + XRT, compiled from source)"
    if [[ -n $(get_state amdnpu) ]]; then info "Already installed, skipping"; return 0; fi
    warn "This builds AMD's driver from source. It's experimental on Debian,"
    warn "downloads several GB and can take 30-60 minutes."
    local answer
    read -r -p "    Build the AMD NPU driver now? [y/N] " answer
    if [[ ! $answer =~ ^[Yy]$ ]]; then info "Skipped. Re-run the script any time to build it."; return 0; fi

    apt_install git build-essential cmake dkms "linux-headers-$ARCH"
    local d="$SRC_DIR/xdna-driver" deb
    track_src "$SRC_DIR"
    if [[ ! -d $d/.git ]]; then
        rm -rf "$d"
        git clone https://github.com/amd/xdna-driver.git "$d"
    fi
    git -C "$d" submodule update --init --recursive

    info "Installing AMD's build dependencies"
    ( cd "$d" && sudo ./tools/amdxdna_deps.sh )

    info "Building XRT (Xilinx Runtime)"
    ( cd "$d/xrt/build" && ./build.sh -npu -opt )
    deb=$(find "$d/xrt/build/Release" -maxdepth 1 -name 'xrt_*-base.deb' | head -n1)
    [[ -n $deb ]] || { warn "XRT package wasn't produced"; return 1; }
    apt_get install -y "$deb"

    info "Building the XDNA kernel driver and plugin"
    ( cd "$d/build" && ./build.sh -release && ./build.sh -package )
    deb=$(find "$d/build" -name 'xrt_plugin*amdxdna*.deb' | head -n1)
    [[ -n $deb ]] || { warn "XDNA plugin package wasn't produced"; return 1; }
    apt_get install -y "$deb"

    add_group render
    set_state amdnpu built
    flag reboot
}

# With Secure Boot on, the kernel only loads DKMS-built modules (NVIDIA, AMD
# NPU) once DKMS's signing key is enrolled in the firmware.
setup_mok() {
    [[ -n $(get_state nvidia) || -n $(get_state amdnpu) ]] || return 0
    [[ -n $(get_state mok) ]] && return 0
    secure_boot_on || return 0

    log "Secure Boot key for the compiled drivers"
    local key=/var/lib/dkms/mok.pub
    if ! sudo test -f "$key"; then
        warn "Secure Boot is on, but DKMS's signing key ($key) wasn't found."
        warn "The compiled drivers may not load until a key is enrolled."
        return 1
    fi
    apt_install mokutil
    if sudo mokutil --test-key "$key" 2>&1 | grep -q 'already enrolled'; then
        info "Key already enrolled"
        set_state mok preexisting
        return 0
    fi
    info "Choose a one-time password now. You'll type it once on the next boot."
    sudo mokutil --import "$key"
    sudo cat "$key" > "$MOK_COPY"
    record "PATH $MOK_COPY"
    set_state mok imported
    flag mok
    flag reboot
}

# Custom-compiled kernels often can't build DKMS drivers (headers in an odd
# place, or built with a different compiler). kernel-headers-setup.sh fixes
# that, so run it first when it sits next to this script.
prepare_custom_kernels() {
    local d v custom=() helper answer
    for d in /lib/modules/*/; do
        v=$(basename "$d")
        [[ -d $d/kernel ]] || continue
        dpkg-query -S "/boot/vmlinuz-$v" >/dev/null 2>&1 && continue
        custom+=("$v")
    done
    (( ${#custom[@]} )) || return 0

    log "Custom kernel(s) found: ${custom[*]}"
    info "Compiled drivers (NVIDIA, AMD NPU) are built for every installed kernel,"
    info "and one unbuildable custom kernel makes the whole driver install fail."
    helper="$(dirname "$(readlink -f "$0")")/kernel-headers-setup.sh"
    if [[ ! -f $helper ]]; then
        warn "Put kernel-headers-setup.sh next to this script to prepare them automatically."
        return 0
    fi
    read -r -p "    Check and prepare them now with kernel-headers-setup.sh? [Y/n] " answer
    [[ $answer =~ ^[Nn] ]] && return 0
    bash "$helper" || warn "kernel-headers-setup.sh reported problems; continuing anyway"
}

# Runs one component with its own error handling, so one failure doesn't stop
# the others, and logs every package it installed even if it failed halfway.
run_component() {
    local rc
    begin_track
    set +e
    ( set -e; "$1" )
    rc=$?
    set -e
    end_track
    if (( rc != 0 )); then FAILED+=("$1"); fi
}

status_of() {
    local s
    s=$(get_state "$1")
    case "$s" in
        "")        echo "not installed" ;;
        installed) echo "installed" ;;
        *)         echo "installed ($s)" ;;
    esac
}

print_summary() {
    log "Summary"
    (( HAS_NVIDIA ))    && info "NVIDIA GPU : $(status_of nvidia)"
    (( HAS_AMD ))       && info "AMD GPU    : $(status_of amdgpu)"
    (( HAS_INTEL ))     && info "Intel GPU  : $(status_of intelgpu)"
    (( HAS_INTEL_NPU )) && info "Intel NPU  : $(status_of intelnpu)"
    (( HAS_AMD_NPU ))   && info "AMD NPU    : $(status_of amdnpu)"
    if (( ${#FAILED[@]} )); then
        warn "Didn't finish: ${FAILED[*]#install_}. See the messages above, then re-run to retry."
    fi
    if has_flag mok; then
        echo
        info "On the next boot a blue 'MOK management' screen appears. Choose"
        info "'Enroll MOK' -> 'Continue' -> 'Yes', type the password you just set,"
        info "then 'Reboot'. If you skip it, the compiled drivers won't load."
    fi
    if has_flag reboot; then
        echo; warn "Reboot to activate the new drivers."
    elif has_flag relogin; then
        echo; warn "Log out and back in so the new group membership takes effect."
    fi
    echo
    info "After rebooting, run virtual-ai-drivers.sh again so it picks up the GPU."
    info "Install log: $LOG   (uninstall with: $(basename "$0") -u)"
}

do_install() {
    init_log
    FLAG_DIR=$(mktemp -d)
    trap 'rm -rf "$FLAG_DIR"' EXIT

    log "Updating package lists"
    apt_get update
    if ! command -v lspci >/dev/null 2>&1; then
        begin_track; apt_install pciutils; end_track
    fi

    detect
    print_detection
    if (( HAS_NVIDIA + HAS_AMD + HAS_INTEL + HAS_INTEL_NPU + HAS_AMD_NPU == 0 )); then
        info "No supported GPUs or NPUs found. Nothing to do."
        return 0
    fi
    local answer
    read -r -p "Install drivers for the devices above? [Y/n] " answer
    [[ $answer =~ ^[Nn] ]] && return 0

    if (( HAS_AMD_NPU )); then prepare_custom_kernels; fi
    if (( HAS_NVIDIA ));    then run_component install_nvidia;    fi
    if (( HAS_AMD ));       then run_component install_amd_gpu;   fi
    if (( HAS_INTEL ));     then run_component install_intel_gpu; fi
    if (( HAS_INTEL_NPU )); then run_component install_intel_npu; fi
    if (( HAS_AMD_NPU ));   then run_component install_amd_npu;   fi
    run_component setup_mok
    print_summary
}

# =========================================================== uninstall ===
do_uninstall() {
    [[ -f $LOG ]] || { echo "No install log at $LOG - nothing to uninstall."; exit 0; }

    local pkgs=() paths=() sysfiles=() groups=() removed=() p
    while read -r p; do
        if [[ -n $p ]] && is_present "$p"; then pkgs+=("$p"); fi
    done < <(sed -n 's/^APT //p' "$LOG")
    while read -r p; do
        if [[ -n $p ]] && ! is_installed "$p"; then removed+=("$p"); fi
    done < <(sed -n 's/^REMOVED //p' "$LOG")
    mapfile -t paths    < <(sed -n 's/^PATH //p'    "$LOG")
    mapfile -t sysfiles < <(sed -n 's/^SYSFILE //p' "$LOG")
    mapfile -t groups   < <(sed -n 's/^GROUP //p'   "$LOG")

    echo "This will remove:"
    echo "    ${#pkgs[@]} apt package(s) this script installed (drivers, firmware, tools)"
    for p in "${sysfiles[@]}"; do echo "    $p"; done
    for p in "${paths[@]}";    do echo "    $p"; done
    for p in "${groups[@]}";   do echo "    $ME from the '$p' group"; done
    for p in "${removed[@]}";  do echo "    and reinstall your original package: $p"; done
    if [[ $(get_state nvidia) ]]; then
        echo "After a reboot, NVIDIA cards fall back to the open-source nouveau driver,"
        echo "and the ai-stack backends will no longer use the GPU."
    fi
    local answer
    read -r -p "Proceed? [y/N] " answer
    [[ $answer =~ ^[Yy]$ ]] || { echo "Cancelled."; exit 0; }

    # Secure Boot key first, while mokutil is still installed.
    if [[ $(get_state mok) == "imported" && -f $MOK_COPY ]] && command -v mokutil >/dev/null; then
        read -r -p "Also remove the driver signing key from Secure Boot? [Y/n] " answer
        if [[ ! $answer =~ ^[Nn] ]]; then
            info "Choose a one-time password; confirm the deletion on the next boot."
            sudo mokutil --delete "$MOK_COPY" || warn "Key removal wasn't scheduled"
        fi
    fi

    for p in "${sysfiles[@]}"; do sudo rm -f -- "$p"; done
    (( ${#sysfiles[@]} )) && { sudo udevadm control --reload-rules || true; }

    for p in "${groups[@]}"; do sudo gpasswd -d "$ME" "$p" >/dev/null || true; done

    for p in "${paths[@]}"; do
        if [[ $p == "$LOG_DIR"/?* && $p != *..* ]]; then rm -rf -- "$p"
        else warn "Refusing to delete $p"; fi
    done

    # Packages a failed install left half-configured are ours and broken:
    # remove them directly first, since apt's dependency checks would choke on them.
    local broken=()
    for p in "${pkgs[@]}"; do is_installed "$p" || broken+=("$p"); done
    if (( ${#broken[@]} )); then
        log "Removing half-installed packages: ${broken[*]}"
        apt_get purge -y "${broken[@]}" || sudo dpkg --purge --force-depends "${broken[@]}" || true
    fi

    # Put back packages apt replaced during install (this also swaps out their replacements).
    if (( ${#removed[@]} )); then
        log "Restoring your original packages: ${removed[*]}"
        apt_get install -y "${removed[@]}" || warn "Couldn't reinstall: ${removed[*]}"
    fi

    local remaining=()
    for p in "${pkgs[@]}"; do is_present "$p" && remaining+=("$p"); done
    pkgs=("${remaining[@]}")

    if (( ${#pkgs[@]} > 0 )); then
        log "Removing apt packages"
        # Mark them as automatically installed, then remove only those that
        # nothing else on the system still depends on.
        sudo apt-mark auto "${pkgs[@]}" >/dev/null
        local removable=() still_needed=()
        mapfile -t removable < <(comm -12 \
            <(printf '%s\n' "${pkgs[@]}" | sort -u) \
            <(apt-get -s autoremove 2>/dev/null | awk '/^Remv /{sub(/:.*/,"",$2); print $2}' | sort -u))
        if (( ${#removable[@]} > 0 )); then apt_get purge -y "${removable[@]}"; fi
        mapfile -t still_needed < <(comm -23 \
            <(printf '%s\n' "${pkgs[@]}" | sort -u) \
            <(printf '%s\n' "${removable[@]}" | sort -u))
        if (( ${#still_needed[@]} > 0 )) && [[ -n ${still_needed[0]} ]]; then
            warn "Kept because other software depends on them: ${still_needed[*]}"
        fi
    fi

    local tmpdir_created=0
    grep -q '^TMPDIR ' "$LOG" && tmpdir_created=1
    rm -f -- "$LOG"
    if [[ $tmpdir_created == 1 ]]; then rmdir "$LOG_DIR" 2>/dev/null || true; fi

    log "Uninstall complete. Reboot to finish switching drivers."
}

# ================================================================ main ===
[[ $EUID -ne 0 ]] || die "Run this as your normal user, not root. It asks for sudo when needed."

case "${1:-}" in
    "")              do_install ;;
    --manual)        init_log; FLAG_DIR=$(mktemp -d); trap 'rm -rf "$FLAG_DIR"' EXIT; manual_driver_package ;;
    --restore)       init_log; FLAG_DIR=$(mktemp -d); trap 'rm -rf "$FLAG_DIR"' EXIT; restore_previous_backup ;;
    -u|--uninstall)  do_uninstall ;;
    -h|--help)       usage ;;
    *)               usage; exit 1 ;;
esac
