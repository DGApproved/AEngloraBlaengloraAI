#!/usr/bin/env bash
set -u

INSTALL_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
AIDEV_ROOT="$(dirname "$INSTALL_DIR")"
TARGET_DIR="$AIDEV_ROOT/SillyTavern"
PREFS="$AIDEV_ROOT/prefs.sh"

echo
echo "SillyTavern"
echo "-----------"
echo "SillyTavern is an optional browser-based chat/frontend interface."
echo "AItech can start it with the session and connect it to a local KoboldCpp API."
echo
echo "Install location:"
echo "  $TARGET_DIR"
echo

if [[ -d "$TARGET_DIR/.git" || -f "$TARGET_DIR/start.sh" ]]; then
    echo "[SillyTavern] Already installed."
    exit 0
fi

read -r -p "Install the SillyTavern release branch now? [y/N]: " answer
[[ "${answer,,}" == "y" ]] || {
    echo "[SillyTavern] Installation skipped."
    exit 0
}

if ! command -v git >/dev/null 2>&1; then
    echo "[SillyTavern] git is required."
    exit 1
fi

if ! command -v node >/dev/null 2>&1; then
    echo "[SillyTavern] Node.js is required. Attempting automatic installation..."
    if command -v brew >/dev/null 2>&1; then
        brew install node
    elif command -v apt >/dev/null 2>&1; then
        sudo apt update && sudo apt install -y nodejs npm
    else
        echo "[SillyTavern] Could not automatically install Node.js (neither brew nor apt found)."
        echo "Please install manually and rerun."
        exit 1
    fi
fi

git clone --depth 1 --branch release \
    https://github.com/SillyTavern/SillyTavern.git \
    "$TARGET_DIR" || exit 1

if [[ -f "$PREFS" ]] && grep -q '^SILLYTAVERN_PATH=' "$PREFS"; then
    if sed --version >/dev/null 2>&1; then
        sed -i "s|^SILLYTAVERN_PATH=.*|SILLYTAVERN_PATH=$TARGET_DIR|" "$PREFS"
    else
        sed -i '' "s|^SILLYTAVERN_PATH=.*|SILLYTAVERN_PATH=$TARGET_DIR|" "$PREFS"
    fi
fi

echo
echo "[SillyTavern] Installed successfully:"
echo "  $TARGET_DIR"
echo "Set SILLYTAVERN_AUTOSTART=1 in AIDev/prefs.sh when automatic startup is desired."
