#!/usr/bin/env bash
# =============================================================================
#  kernel-headers-setup.sh  -  Make custom kernels buildable for DKMS drivers
#
#  DKMS (which compiles NVIDIA and other out-of-tree drivers) looks for a
#  kernel's build files only at /lib/modules/<version>/build, and compiles
#  with whatever "gcc" is on the system. A kernel you built yourself can fail
#  on both counts. For every installed kernel that didn't come from a package,
#  this script:
#
#    1. Finds its build tree (or asks for the folder you ran "make install" in)
#    2. Checks that the tree has everything DKMS needs
#    3. Detects which compiler built the kernel. If it differs from the system
#       GCC, it finds that exact compiler on your system, or installs it from
#       apt, or downloads and compiles that exact GCC version, and makes DKMS
#       use it for that kernel only (your other kernels keep the system GCC)
#    4. Copies or symlinks the build files to the standard location
#    5. Test-builds a tiny module to prove driver builds now work
#    6. Optionally rebuilds DKMS drivers and finishes stuck apt installs
#
#  Usage:
#    ./kernel-headers-setup.sh       Set up (safe to re-run)
#    ./kernel-headers-setup.sh -u    Undo everything this script did
#
#  Every change is recorded in ~/.tmp/.kernelclog, which -u uses to undo it.
# =============================================================================
set -euo pipefail

MODULES_DIR="${MODULES_DIR:-/lib/modules}"
USRSRC_DIR="${USRSRC_DIR:-/usr/src}"
BOOT_DIR="${BOOT_DIR:-/boot}"
GCC_PREFIX_ROOT="${GCC_PREFIX_ROOT:-/opt/kernel-gcc}"
LOG_DIR="$HOME/.tmp"
LOG="$LOG_DIR/.kernelclog"
GCC_WORK="$LOG_DIR/kernel-gcc-build"

log()  { printf '\n\033[1;36m==> %s\033[0m\n' "$*"; }
info() { printf '    %s\n' "$*"; }
ok()   { printf '    \033[1;32m[ok]\033[0m %s\n' "$*"; }
warn() { printf '\033[1;33m[!] %s\033[0m\n' "$*"; }
bad()  { printf '    \033[1;31m[missing]\033[0m %s\n' "$*"; }
die()  { printf '\033[1;31m[x] %s\033[0m\n' "$*"; exit 1; }

usage() {
    cat <<EOF
Usage: $(basename "$0") [option]
  (none)   Find custom kernels and make them ready for DKMS driver builds
  -u       Undo everything this script did (uses $LOG)
  -h       Show this help
EOF
}

# =========================================================== change log ===
# Fields are TAB-separated so paths with spaces survive:
#   TMPDIR  <dir>                 ~/.tmp was created by this script
#   COPY    <dir>                 headers copy in /usr/src created by this script
#   LINK    <link>  <old target>  link this script set ("-" = didn't exist)
#   BACKUP  <orig>  <backup>      real folder moved aside to make room
#   SYSPATH <dir>                 compiler this script built and installed
#   PATH    <dir>                 temporary folder in your home
#   APT     <package>             apt package this script installed
#   DONE    <version> <mode>      kernel finished (copy, symlink, copy+gcc)

init_log() {
    local created=0
    if [[ ! -d $LOG_DIR ]]; then mkdir -p "$LOG_DIR"; created=1; fi
    if [[ ! -f $LOG ]]; then
        echo "# kernel headers setup log - used by 'kernel-headers-setup.sh -u'. Do not edit." > "$LOG"
    fi
    if [[ $created == 1 ]]; then record TMPDIR "$LOG_DIR"; fi
}

record() {
    local line
    line=$(IFS=$'\t'; echo "$*")
    grep -qxF -- "$line" "$LOG" 2>/dev/null || echo "$line" >> "$LOG"
}
get_state() { awk -F'\t' -v k="$1" '$1=="DONE" && $2==k {s=$3} END {print s}' "$LOG"; }
set_state() {
    awk -F'\t' -v k="$1" '!($1=="DONE" && $2==k)' "$LOG" > "$LOG.tmp" && mv "$LOG.tmp" "$LOG"
    record DONE "$1" "$2"
}

# ================================================================== apt ===
apt_get()        { sudo DEBIAN_FRONTEND=noninteractive apt-get "$@"; }
is_installed()   { dpkg-query -W -f='${Status}' "$1" 2>/dev/null | grep -q 'install ok installed'; }
installed_list() { dpkg-query -W -f='${db:Status-Abbrev} ${Package}\n' 2>/dev/null | awk 'substr($1,2,1) !~ /[nc]/ {print $2}' | sort -u; }
pkg_available() {
    local c
    c=$(apt-cache policy "$1" 2>/dev/null | awk '/Candidate:/ {print $2; exit}')
    [[ -n $c && $c != "(none)" ]]
}

# Installs missing packages and logs every newly installed package
# (including dependencies) so -u can remove them again.
apt_install() {
    local missing=() p before
    for p in "$@"; do is_installed "$p" || missing+=("$p"); done
    (( ${#missing[@]} )) || return 0
    info "Installing: ${missing[*]}"
    before=$(installed_list)
    apt_get install -y "${missing[@]}" || true
    while read -r p; do
        if [[ -n $p ]]; then record APT "$p"; fi
    done < <(comm -13 <(echo "$before") <(installed_list))
    for p in "${missing[@]}"; do is_installed "$p" || { warn "Couldn't install $p"; return 1; }; done
}

# ===================================================== kernel inspection ===
arch_dir() {
    case "$(uname -m)" in
        x86_64|i?86) echo x86 ;;
        aarch64)     echo arm64 ;;
        armv*)       echo arm ;;
        *)           uname -m ;;
    esac
}

# A kernel is "from a package" if dpkg owns its kernel image or modules.
is_packaged() {
    local v=$1
    dpkg-query -S "$BOOT_DIR/vmlinuz-$v" >/dev/null 2>&1 ||
    dpkg-query -S "$MODULES_DIR/$v/kernel" >/dev/null 2>&1
}

headers_ok() {
    local b="$MODULES_DIR/$1/build"
    [[ -f $b/Makefile && -f $b/.config && -f $b/Module.symvers &&
       -f $b/include/generated/autoconf.h && -e $b/scripts/mod/modpost ]]
}

kconfig() { sed -n "s/^$2=\"\{0,1\}\([^\"]*\)\"\{0,1\}\$/\1/p" "$1/.config" 2>/dev/null; }

# The part of "gcc --version" that identifies the exact compiler build, with
# the program name removed: "gcc (GCC) 16.0.0 20251102 (experimental)" and
# "gcc-16 (GCC) 16.0.0 20251102 (experimental)" are the same compiler.
cc_id() { sed -E 's/^[^ ]+ //' <<<"$1"; }
cc_version_line() { "$1" --version 2>/dev/null | head -n1; }

# Loads each of the kernel's GCC plugins into a compiler. Plugins only load
# into the exact GCC build they were made for, so this is the decisive test.
plugins_load() {
    local cc=$1 tree=$2 so
    for so in "$tree"/scripts/gcc-plugins/*.so; do
        [[ -e $so ]] || continue
        echo 'int x;' | "$cc" -fplugin="$so" -x c -c -o /dev/null - >/dev/null 2>&1 || return 1
    done
    return 0
}

# Checks a kernel build tree.
#   returns 0: usable with the system GCC
#           1: unusable (files missing or wrong version)
#           2: usable, but only with the compiler that built the kernel
check_tree() {
    local t=$1 want=$2 fail=0 arch rel f
    arch=$(arch_dir)

    if [[ -f $t/include/config/kernel.release ]]; then
        rel=$(< "$t/include/config/kernel.release")
        if [[ $rel == "$want" ]]; then ok "Kernel version matches: $rel"
        else bad "This tree is for kernel '$rel', not '$want'"; return 1; fi
    else
        bad "include/config/kernel.release - this folder hasn't been built (run 'make' in it)"
        return 1
    fi

    for f in Makefile .config Module.symvers include/generated/autoconf.h \
             include/generated/utsrelease.h "arch/$arch/include/generated" \
             scripts/mod/modpost scripts/basic/fixdep; do
        if [[ -e $t/$f ]]; then ok "$f"; else bad "$f"; fail=1; fi
    done
    if [[ $(kconfig "$t" CONFIG_OBJTOOL) == y ]]; then
        if [[ -x $t/tools/objtool/objtool ]]; then ok "tools/objtool/objtool"
        else bad "tools/objtool/objtool"; fail=1; fi
    fi
    if [[ $(kconfig "$t" CONFIG_MODULE_SIG) == y ]]; then
        if [[ -x $t/scripts/sign-file ]]; then ok "scripts/sign-file (module signing)"
        else bad "scripts/sign-file (needed to sign modules)"; fail=1; fi
    fi
    if [[ $(kconfig "$t" CONFIG_GCC_PLUGINS) == y ]]; then
        if compgen -G "$t/scripts/gcc-plugins/*.so" >/dev/null; then ok "scripts/gcc-plugins/*.so"
        else bad "scripts/gcc-plugins/*.so (GCC plugins)"; fail=1; fi
    fi
    if (( fail )); then
        warn "Some build files are missing. Usually 'make clean' removed them."
        warn "Fix: in that folder run   make -j\$(nproc)   (same .config), then re-run this script."
        return 1
    fi

    if [[ $(kconfig "$t" CONFIG_CC_IS_CLANG) == y ]]; then
        warn "This kernel was built with Clang. DKMS uses GCC; Clang-built kernels"
        warn "usually need 'LLVM=1' set for DKMS builds. Not handled by this script."
        return 0
    fi

    KERNEL_CC=$(kconfig "$t" CONFIG_CC_VERSION_TEXT)
    local sys
    sys=$(cc_version_line gcc || true)
    info "Kernel was compiled with: $KERNEL_CC"
    info "System compiler:          ${sys:-(gcc not installed)}"
    if [[ -z $sys ]]; then
        warn "gcc isn't installed, so nothing can be compiled yet (sudo apt install build-essential)."
        return 1
    fi
    if [[ $(cc_id "$KERNEL_CC") == "$(cc_id "$sys")" ]]; then
        ok "Same compiler"
        return 0
    fi
    if [[ $(kconfig "$t" CONFIG_GCC_PLUGINS) == y ]]; then
        warn "Different compiler, and this kernel uses GCC plugins, which only load into"
        warn "the exact GCC build that made them. Drivers must use the kernel's compiler."
        return 2
    fi
    local km sm
    km=$(grep -oE '[0-9]+\.[0-9]+' <<<"$(cc_id "$KERNEL_CC")" | head -n1 | cut -d. -f1)
    sm=$(grep -oE '[0-9]+\.[0-9]+' <<<"$(cc_id "$sys")" | head -n1 | cut -d. -f1)
    if [[ $km != "$sm" ]]; then
        warn "Different GCC major version ($km vs $sm). Drivers should use the kernel's compiler."
        return 2
    fi
    info "Minor compiler difference only; driver builds normally work fine."
    return 0
}

# ============================================== finding the right compiler ===
cc_matches() {
    local cc=$1 tree=$2 line
    line=$(cc_version_line "$cc") || return 1
    [[ $(cc_id "$line") == "$(cc_id "$KERNEL_CC")" ]] || return 1
    plugins_load "$cc" "$tree"
}

candidate_ccs() {
    local n
    {
        compgen -c | grep -E '^(x86_64-linux-gnu-)?gcc(-[0-9][0-9.]*)?$' | sort -u |
            while read -r n; do command -v "$n"; done
        printf '%s\n' /usr/local/bin/gcc* /usr/local/*/bin/gcc /opt/*/bin/gcc* \
                      /opt/*/*/bin/gcc* "$GCC_PREFIX_ROOT"/*/bin/gcc \
                      /usr/lib/gcc-snapshot/bin/gcc "$HOME"/.local/bin/gcc* \
                      "$HOME"/*/bin/gcc "$HOME"/.*/bin/gcc
    } 2>/dev/null | while read -r n; do
        [[ -f $n && -x $n ]] && readlink -f "$n"
    done | awk '!seen[$0]++'
}

# Sets FOUND_CC to the compiler that built the kernel, if it's on this system.
find_matching_cc() {
    local tree=$1 c answer
    FOUND_CC=""
    info "Looking for '$KERNEL_CC' on this system..."
    while read -r c; do
        if cc_matches "$c" "$tree"; then FOUND_CC=$c; return 0; fi
    done < <(candidate_ccs)

    read -r -p "    Not in the usual places. Search the whole system (may take a minute)? [Y/n] " answer || true
    if [[ ! $answer =~ ^[Nn] ]]; then
        while read -r c; do
            if cc_matches "$c" "$tree"; then FOUND_CC=$c; return 0; fi
        done < <(find / \( -path /proc -o -path /sys -o -path /dev -o -path /run \) -prune -o \
                      -type f \( -name gcc -o -name 'gcc-[0-9]*' -o -name 'x86_64-*-gcc' \) \
                      -path '*/bin/*' -perm -u+x -print 2>/dev/null)
    fi
    read -e -r -p "    If you know where it is, enter the path to that gcc (or leave empty): " c || true
    if [[ -n $c ]]; then
        if cc_matches "$c" "$tree"; then FOUND_CC=$(readlink -f "$c"); return 0; fi
        warn "$c is not the compiler that built this kernel ($(cc_version_line "$c" || echo 'not runnable'))"
    fi
    return 1
}

# Installs or compiles the exact compiler named in $KERNEL_CC. Sets FOUND_CC.
obtain_cc() {
    local tree=$1 id vendor ver major date phase answer
    id=$(cc_id "$KERNEL_CC")
    vendor=$(sed -nE 's/^[^(]*\(([^)]*)\).*/\1/p' <<<"$KERNEL_CC")
    ver=$(grep -oE '[0-9]+\.[0-9]+\.[0-9]+' <<<"${id#*) }" | head -n1 || true)
    major=${ver%%.*}
    date=$(grep -oE '(^| )[0-9]{8}( |$)' <<<"${id#*) }" | tr -d ' ' | head -n1 || true)
    phase=$(grep -oE '\((experimental|prerelease)\)' <<<"$id" | tr -d '()' || true)

    if [[ $vendor == Debian* ]]; then
        info "That compiler is Debian's GCC $major."
        local pkgs=("gcc-$major")
        [[ $(kconfig "$tree" CONFIG_GCC_PLUGINS) == y ]] && pkgs+=("gcc-$major-plugin-dev")
        if ! pkg_available "gcc-$major"; then
            warn "gcc-$major isn't available from your repositories."; return 1
        fi
        apt_install "${pkgs[@]}" || return 1
        if cc_matches "/usr/bin/gcc-$major" "$tree"; then FOUND_CC="/usr/bin/gcc-$major"; return 0; fi
        warn "Debian's current gcc-$major ($(cc_version_line "/usr/bin/gcc-$major")) isn't the same"
        warn "build as the one that compiled this kernel, and its plugins won't load."
        return 1
    fi
    if [[ $vendor != "GCC" || -z $ver ]]; then
        warn "Don't know how to obtain '$KERNEL_CC' automatically."
        return 1
    fi

    local name url="" branch=""
    if [[ -n $date ]]; then
        name="gcc-$major-$date"
        url="https://gcc.gnu.org/pub/gcc/snapshots/$major-$date/gcc-$major-$date.tar.xz"
        if [[ $phase == prerelease ]]; then branch="releases/gcc-$major"; else branch="master"; fi
    else
        name="gcc-$ver"
        url="https://ftp.gnu.org/gnu/gcc/gcc-$ver/gcc-$ver.tar.xz"
    fi
    local prefix="$GCC_PREFIX_ROOT/$name"

    if cc_matches "$prefix/bin/gcc" "$tree"; then FOUND_CC="$prefix/bin/gcc"; return 0; fi
    echo
    warn "The exact compiler ($KERNEL_CC) isn't on this system."
    info "This script can download GCC's source for that version and compile it into"
    info "$prefix. It's only used for building drivers for this kernel."
    info "It needs about 10 GB of temporary space and takes roughly 1-2 hours."
    read -r -p "    Download and compile $name now? [y/N] " answer || true
    [[ $answer =~ ^[Yy]$ ]] || return 1

    build_gcc "$name" "$url" "$branch" "$date" "$prefix" || return 1
    if cc_matches "$prefix/bin/gcc" "$tree"; then FOUND_CC="$prefix/bin/gcc"; return 0; fi
    warn "The compiled GCC runs, but the kernel's plugins still won't load into it."
    warn "Its exact build differs from the original ($(cc_version_line "$prefix/bin/gcc"))."
    return 1
}

build_gcc() {
    local name=$1 url=$2 branch=$3 date=$4 prefix=$5
    log "Building $name"
    apt_install build-essential libgmp-dev libmpfr-dev libmpc-dev flex bison \
                curl xz-utils git || return 1

    record PATH "$GCC_WORK"
    rm -rf "$GCC_WORK"
    mkdir -p "$GCC_WORK/src" "$GCC_WORK/build"

    local mirror got=0 tail="${url#https://gcc.gnu.org/pub/gcc/}"
    for mirror in "$url" \
                  "https://ftp.cs.uni-frankfurt.de/misc/gcc/$tail" \
                  "https://cygnus.mirrorservice.org/gcc/$tail"; do
        [[ $mirror == "$url" || $url == https://gcc.gnu.org/* ]] || continue
        info "Downloading $mirror"
        if curl -fL --retry 3 -o "$GCC_WORK/src.tar.xz" "$mirror"; then got=1; break; fi
    done
    if (( got )); then
        tar -xJf "$GCC_WORK/src.tar.xz" -C "$GCC_WORK/src" --strip-components=1
        rm -f "$GCC_WORK/src.tar.xz"
    elif [[ -n $branch ]]; then
        # Old snapshots get deleted from the server; rebuild the same day from git.
        info "Snapshot no longer on the server; using GCC's git history for $date instead"
        git clone --filter=blob:none --no-checkout --single-branch --branch "$branch" \
            https://gcc.gnu.org/git/gcc.git "$GCC_WORK/src"
        local when commit
        when="${date:0:4}-${date:4:2}-${date:6:2} 23:59:59 +0000"
        commit=$(git -C "$GCC_WORK/src" rev-list -1 --before="$when" "$branch")
        [[ -n $commit ]] || { warn "No GCC commit found for $date"; return 1; }
        git -C "$GCC_WORK/src" checkout -q "$commit"
        info "Using commit $commit (version date $(< "$GCC_WORK/src/gcc/DATESTAMP"))"
    else
        warn "Couldn't download $url"; return 1
    fi

    info "Configuring"
    ( cd "$GCC_WORK/build" && "$GCC_WORK/src/configure" --prefix="$prefix" \
        --enable-languages=c --enable-plugin --disable-multilib --disable-werror ) \
        > "$GCC_WORK/configure.log" 2>&1 || { warn "configure failed, see $GCC_WORK/configure.log"; return 1; }

    info "Compiling (full 3-stage bootstrap, the same way GCC is normally built)."
    info "This is the long part. Progress: $GCC_WORK/build.log"
    ( cd "$GCC_WORK/build" && make -j"$(nproc)" ) > "$GCC_WORK/build.log" 2>&1 \
        || { tail -n 20 "$GCC_WORK/build.log"; warn "GCC build failed, see $GCC_WORK/build.log"; return 1; }

    record SYSPATH "$prefix"
    ( cd "$GCC_WORK/build" && sudo make install ) > "$GCC_WORK/install.log" 2>&1 \
        || { warn "GCC install failed, see $GCC_WORK/install.log"; return 1; }
    ok "Installed $name to $prefix"
    rm -rf "$GCC_WORK"
}

# Makes the headers copy compile with a specific compiler. Only the copy in
# /usr/src is changed, never your own kernel source folder. "override" wins
# over every later CC assignment, and over a CC= that a driver's own build
# script might pass on the make command line; filtering MAKEOVERRIDES stops
# such a CC= from reaching the sub-builds that compile each file.
pin_compiler() {
    local dir=$1 cc=$2 v=$3 mk tmp
    mk="$dir/Makefile"

    # Driver build scripts (NVIDIA's included) compare "$CC --version" with the
    # kernel's record, which includes the program name ("gcc"). A compiler
    # installed as "gcc-16" prints "gcc-16 (GCC) ...", so give it a "gcc"
    # name. GCC follows the link to find the rest of its own files.
    if [[ $(basename "$cc") != gcc ]]; then
        local linkdir="$GCC_PREFIX_ROOT/$v-cc"
        record SYSPATH "$linkdir"
        sudo mkdir -p "$linkdir"
        sudo ln -sfn -- "$cc" "$linkdir/gcc"
        cc="$linkdir/gcc"
    fi

    if grep -q '^# >>> kernel-headers-setup.sh' "$mk"; then
        sudo sed -i '/^# >>> kernel-headers-setup.sh/,/^# <<< kernel-headers-setup.sh/d' "$mk"
    fi
    tmp=$(mktemp)
    {
        echo "# >>> kernel-headers-setup.sh: drivers must use the compiler this kernel was built with"
        echo "override CC := $cc"
        echo 'MAKEOVERRIDES := $(filter-out CC=%,$(MAKEOVERRIDES))'
        echo "# <<< kernel-headers-setup.sh"
        cat "$mk"
    } > "$tmp"
    sudo cp "$tmp" "$mk"
    rm -f "$tmp"
    info "Driver builds for this kernel will use: $cc"

    # The kernel passes its GCC plugins as "-fplugin=./scripts/gcc-plugins/...",
    # relative to the kernel folder. NVIDIA's feature tests (conftest) compile
    # from a different folder, can't find the plugins, fail, and the driver then
    # misdetects the kernel. Absolute paths work from anywhere.
    local f n=0
    while read -r f; do
        sudo sed -i "s#\$(objtree)/scripts/gcc-plugins/#$dir/scripts/gcc-plugins/#g" "$f"
        n=$((n + 1))
    done < <(grep -rlF '$(objtree)/scripts/gcc-plugins/' "$dir/Makefile" "$dir/scripts" "$dir/arch" \
                 --include='Makefile*' 2>/dev/null || true)
    if (( n )); then info "Made the GCC plugin paths absolute in $n build file(s)"
    elif [[ $(kconfig "$dir" CONFIG_GCC_PLUGINS) == y ]] && ! grep -rqF "$dir/scripts/gcc-plugins/" "$dir/scripts" 2>/dev/null; then
        warn "Couldn't find where this kernel sets its GCC plugin paths; NVIDIA's feature"
        warn "tests may still fail. Please report: grep -rn fplugin $dir/scripts/Makefile.*"
    fi
}

# ============================================================== linking ===
set_link() {
    local link=$1 target=$2 old="-"
    if [[ -L $link ]]; then
        old=$(readlink "$link")
    elif [[ -e $link ]]; then
        local backup="$link.kernelc-backup"
        info "Moving existing folder $link aside to $backup"
        sudo mv -- "$link" "$backup"
        record BACKUP "$link" "$backup"
    fi
    if ! awk -F'\t' -v l="$link" '$1=="LINK" && $2==l {f=1} END {exit !f}' "$LOG"; then
        record LINK "$link" "$old"
    fi
    sudo ln -sfn -- "$target" "$link"
    info "$link -> $target"
}

copy_tree() {
    local src=$1 dest=$2
    if [[ $(readlink -f "$src") == "$(readlink -f "$dest")" ]]; then return 0; fi
    if [[ -e $dest ]] && ! grep -qF "$(printf 'COPY\t%s' "$dest")" "$LOG"; then
        die "$dest already exists and wasn't created by this script. Remove or rename it first."
    fi
    info "Copying build files to $dest (skipping object files, git data and docs)"
    record COPY "$dest"
    sudo rm -rf -- "$dest"
    sudo mkdir -p -- "$dest"
    sudo tar -C "$src" \
        --exclude='./.git' --exclude='./Documentation' \
        --exclude='*.o' --exclude='*.ko' --exclude='*.a' --exclude='*.mod.c' \
        -cf - . | sudo tar -C "$dest" -xf -
    info "Copied $(sudo du -sh "$dest" | cut -f1)"
}

# Builds a tiny "hello" module the same way DKMS builds drivers.
test_build() {
    local v=$1 d rc
    d=$(mktemp -d)
    cat > "$d/kc_test.c" <<'EOF'
#include <linux/module.h>
MODULE_LICENSE("GPL");
static int __init kc_init(void) { return 0; }
static void __exit kc_exit(void) { }
module_init(kc_init);
module_exit(kc_exit);
EOF
    echo 'obj-m := kc_test.o' > "$d/Makefile"
    info "Test-building a small module against $v..."
    if make -C "$MODULES_DIR/$v/build" M="$d" modules > "$d/log" 2>&1 && [[ -f $d/kc_test.ko ]]; then
        ok "Test module built: driver builds for $v work"
        rc=0
    else
        bad "Test module failed to build. Last lines of the build output:"
        grep -E 'error|Error' "$d/log" | tail -n 8 | sed 's/^/        /'
        rc=1
    fi
    rm -rf "$d"
    return $rc
}

# ============================================================== kernels ===
setup_kernel() {
    local v=$1 tree="" mode answer rc target cc=""
    log "Kernel $v"

    if [[ $(get_state "$v") == copy+gcc ]] && headers_ok "$v"; then
        local pinned dir
        dir=$(readlink -f "$MODULES_DIR/$v/build")
        pinned=$(sed -n 's/^override CC := //p' "$dir/Makefile" | head -n1)
        if [[ -n $pinned ]]; then
            pin_compiler "$dir" "$(readlink -f "$pinned")" "$v" >/dev/null
            touch "$CHANGED_FLAG"
        fi
    fi
    if [[ -n $(get_state "$v") ]] && headers_ok "$v" && test_build "$v"; then
        info "Already set up ($(get_state "$v")), skipping"
        return 0
    fi

    if headers_ok "$v"; then
        tree=$(readlink -f "$MODULES_DIR/$v/build")
        info "Headers found at $MODULES_DIR/$v/build -> $tree"
        if check_tree "$tree" "$v"; then rc=0; else rc=$?; fi
        (( rc == 1 )) && return 1
        if (( rc == 0 )); then
            if test_build "$v"; then ok "Nothing to change"; return 0; fi
            warn "The headers look complete, but the test build fails (errors above)."
            return 1
        fi
    else
        info "Current link: $(readlink "$MODULES_DIR/$v/build" 2>/dev/null || echo '(none)')"
        while true; do
            echo
            info "Enter the full path, starting from /, to the kernel source folder"
            info "where you ran 'make' and 'make install' for this kernel."
            info "(Tab completes paths. Leave empty to skip this kernel.)"
            read -e -r -p "    Path: " tree || true
            [[ -z $tree ]] && { info "Skipped"; return 0; }
            tree="${tree%/}"
            if [[ $tree != /* ]]; then warn "The path must start with /"; continue; fi
            if [[ ! -d $tree ]]; then warn "No folder at $tree"; continue; fi
            echo
            if check_tree "$tree" "$v"; then rc=0; else rc=$?; fi
            (( rc != 1 )) && break
            read -r -p "    Try a different folder? [Y/n] " answer || true
            [[ $answer =~ ^[Nn] ]] && return 1
        done
    fi

    target="$USRSRC_DIR/linux-headers-$v"
    if (( rc == 2 )); then
        log "Matching compiler for $v"
        if ! find_matching_cc "$tree" && ! obtain_cc "$tree"; then
            warn "Without the kernel's own compiler, drivers can't be built for $v."
            warn "The alternative is rebuilding this kernel with the system GCC."
            return 1
        fi
        cc=$FOUND_CC
        ok "Found the kernel's compiler: $cc"
        info "A headers copy is needed so the compiler can be set without touching your source folder."
        mode="copy+gcc"
    else
        echo
        info "How should the headers be made available?"
        info "  c) Copy the needed files to $target  (recommended:"
        info "     keeps working even if you move, clean or delete your source folder)"
        info "  s) Symlink to $tree  (no extra disk space, but the folder"
        info "     must stay where it is and must not be cleaned)"
        read -r -p "    Choice [C/s]: " mode || true
        if [[ $mode =~ ^[Ss] ]]; then mode="symlink"; target="$tree"; else mode="copy"; fi
    fi

    if [[ $mode != symlink ]]; then copy_tree "$tree" "$target"; fi
    if [[ $mode == copy+gcc ]]; then pin_compiler "$target" "$cc" "$v" || return 1; fi
    set_link "$MODULES_DIR/$v/build"  "$target"
    set_link "$MODULES_DIR/$v/source" "$target"

    if headers_ok "$v" && test_build "$v"; then
        set_state "$v" "$mode"
        touch "$CHANGED_FLAG"
    else
        warn "Setup finished, but the test build still fails (see above)."
        return 1
    fi
}

offer_rebuild() {
    [[ -e $CHANGED_FLAG ]] || return 0
    local answer v
    if command -v dkms >/dev/null 2>&1; then
        echo
        read -r -p "Rebuild DKMS drivers (e.g. NVIDIA) for the fixed kernel(s) now? [Y/n] " answer || true
        if [[ ! $answer =~ ^[Nn] ]]; then
            for v in "${KERNELS[@]}"; do
                [[ -n $(get_state "$v") ]] || continue
                log "Building DKMS modules for $v"
                if ! sudo dkms autoinstall -k "$v"; then
                    warn "DKMS build failed for $v (see the log path printed above)"
                    echo "$v" >> "$DKMS_FAILED"
                fi
            done
        fi
    fi
    if dpkg-query -W -f='${db:Status-Abbrev} ${Package}\n' 2>/dev/null | awk '$1 !~ /^(ii|rc|un|pn)/' | grep -q .; then
        echo
        warn "Some packages are half-installed (for example nvidia-driver after a failed build)."
        read -r -p "Finish configuring them now (sudo dpkg --configure -a)? [Y/n] " answer || true
        [[ $answer =~ ^[Nn] ]] || sudo dpkg --configure -a || warn "Some packages still couldn't be configured"
    fi
    return 0
}

do_setup() {
    init_log
    CHANGED_FLAG="$(mktemp -u)"
    DKMS_FAILED="$(mktemp)"
    trap 'rm -f "$CHANGED_FLAG" "$DKMS_FAILED"' EXIT
    KERNELS=()
    local d v running custom=() failed=() rc
    running=$(uname -r)

    log "Installed kernels"
    for d in "$MODULES_DIR"/*/; do
        v=$(basename "$d")
        [[ -d $d/kernel || -f $d/modules.order ]] || continue
        local tag="" hdr
        [[ $v == "$running" ]] && tag=" (running)"
        if headers_ok "$v"; then hdr="headers found"; else hdr="headers MISSING"; fi
        if is_packaged "$v"; then
            info "$v$tag - from a package, $hdr"
            if [[ $hdr == "headers MISSING" ]]; then
                info "    -> install its headers package, e.g.: sudo apt install linux-headers-$v"
            fi
        else
            info "$v$tag - CUSTOM (not from a package), $hdr"
            custom+=("$v")
        fi
    done

    if (( ${#custom[@]} == 0 )); then
        echo; info "No custom kernels found. Nothing to do."
        return 0
    fi
    KERNELS=("${custom[@]}")

    for v in "${custom[@]}"; do
        set +e; ( set -e; setup_kernel "$v" ); rc=$?; set -e
        (( rc == 0 )) || failed+=("$v")
    done

    offer_rebuild

    log "Summary"
    for v in "${custom[@]}"; do
        if [[ " ${failed[*]} " == *" $v "* ]]; then bad "$v: driver builds still won't work"
        else ok "$v: kernel set up for driver builds ($(get_state "$v" | sed 's/^$/no changes needed/'))"; fi
        if grep -qxF "$v" "$DKMS_FAILED"; then
            bad "$v: but DKMS drivers (e.g. NVIDIA) still failed to build. Check:"
            info "    grep -nE 'error:' /var/lib/dkms/*/*/build/make.log | head"
        fi
    done
    (( ${#failed[@]} == 0 )) || warn "Not finished: ${failed[*]}. Re-run the script after fixing the issues above."
    echo
    info "Change log: $LOG   (undo with: $(basename "$0") -u)"
}

# ============================================================== undo ===
do_uninstall() {
    [[ -f $LOG ]] || { echo "No log at $LOG - nothing to undo."; exit 0; }

    local links=() olds=() copies=() borig=() bback=() syspaths=() paths=() pkgs=() kind a b i
    while IFS=$'\t' read -r kind a b; do
        case "$kind" in
            LINK)    links+=("$a"); olds+=("$b") ;;
            COPY)    copies+=("$a") ;;
            BACKUP)  borig+=("$a"); bback+=("$b") ;;
            SYSPATH) syspaths+=("$a") ;;
            PATH)    paths+=("$a") ;;
            APT)     if is_installed "$a"; then pkgs+=("$a"); fi ;;
        esac
    done < "$LOG"

    echo "This will:"
    for i in "${!links[@]}"; do
        if [[ ${olds[$i]} == "-" ]]; then echo "    remove link ${links[$i]}"
        else echo "    restore ${links[$i]} -> ${olds[$i]}"; fi
    done
    for i in "${!borig[@]}"; do echo "    move ${bback[$i]} back to ${borig[$i]}"; done
    for a in "${copies[@]}";   do echo "    delete the headers copy $a"; done
    for a in "${syspaths[@]}"; do echo "    delete the compiler this script built: $a"; done
    (( ${#pkgs[@]} )) && echo "    remove ${#pkgs[@]} apt package(s) this script installed"
    echo "Your kernel source folders are never touched. Drivers already built by"
    echo "DKMS keep working, but can't be rebuilt for those kernels afterwards."
    local answer
    read -r -p "Proceed? [y/N] " answer || true
    [[ $answer =~ ^[Yy]$ ]] || { echo "Cancelled."; exit 0; }

    for i in "${!links[@]}"; do
        sudo rm -f -- "${links[$i]}"
        if [[ ${olds[$i]} != "-" ]]; then sudo ln -sfn -- "${olds[$i]}" "${links[$i]}"; fi
        info "Restored ${links[$i]}"
    done
    for i in "${!borig[@]}"; do
        if [[ -e ${bback[$i]} && ! -e ${borig[$i]} ]]; then sudo mv -- "${bback[$i]}" "${borig[$i]}"; fi
    done
    for a in "${copies[@]}"; do
        if [[ $a == "$USRSRC_DIR"/linux-headers-?* && $a != *..* ]]; then sudo rm -rf -- "$a"; info "Deleted $a"
        else warn "Refusing to delete $a"; fi
    done
    for a in "${syspaths[@]}"; do
        if [[ $a == "$GCC_PREFIX_ROOT"/?* && $a != *..* ]]; then sudo rm -rf -- "$a"; info "Deleted $a"
        else warn "Refusing to delete $a"; fi
    done
    rmdir "$GCC_PREFIX_ROOT" 2>/dev/null || true
    for a in "${paths[@]}"; do
        if [[ $a == "$LOG_DIR"/?* && $a != *..* ]]; then rm -rf -- "$a"; fi
    done

    if (( ${#pkgs[@]} > 0 )); then
        log "Removing apt packages"
        sudo apt-mark auto "${pkgs[@]}" >/dev/null
        local removable=()
        mapfile -t removable < <(comm -12 \
            <(printf '%s\n' "${pkgs[@]}" | sort -u) \
            <(apt-get -s autoremove 2>/dev/null | awk '/^Remv /{sub(/:.*/,"",$2); print $2}' | sort -u))
        if (( ${#removable[@]} > 0 )); then apt_get purge -y "${removable[@]}"; fi
        if (( ${#removable[@]} < ${#pkgs[@]} )); then
            info "Some packages were kept because other software depends on them."
        fi
    fi

    local tmpdir_created=0
    grep -q $'^TMPDIR\t' "$LOG" && tmpdir_created=1
    rm -f -- "$LOG"
    if [[ $tmpdir_created == 1 ]]; then rmdir "$LOG_DIR" 2>/dev/null || true; fi
    log "Undo complete"
}

# ================================================================ main ===
[[ $EUID -ne 0 ]] || die "Run this as your normal user, not root. It asks for sudo when needed."

case "${1:-}" in
    "")              do_setup ;;
    -u|--uninstall)  do_uninstall ;;
    -h|--help)       usage ;;
    *)               usage; exit 1 ;;
esac
