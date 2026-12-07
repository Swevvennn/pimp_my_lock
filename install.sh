#!/usr/bin/env bash
# Zero-sudo installer for pimp_my_lock (42 Le Havre edition)
set -euo pipefail

REPO_DIR="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"
BIN_DIR="${HOME}/.local/bin"
CONFIG_DIR="${XDG_CONFIG_HOME:-${HOME}/.config}/pimp_my_lock"
CONFIG_FILE="${CONFIG_DIR}/config.ini"
APP_DIR="${HOME}/.local/share/applications"
DESKTOP_FILE="${APP_DIR}/pimp-my-lock-settings.desktop"
EXT_UUID="lockscreen@pimpmylock.sh"
EXT_SRC="${REPO_DIR}/gnome-extension/${EXT_UUID}"
EXT_DST="${HOME}/.local/share/gnome-shell/extensions/${EXT_UUID}"

INSTALL_EXT=1
INSTALL_KEYBIND=1
KEYBIND="<Super>l"

while [[ $# -gt 0 ]]; do
    case "$1" in
        --no-extension) INSTALL_EXT=0; shift ;;
        --no-keybind) INSTALL_KEYBIND=0; shift ;;
        --keybind)
            if [[ $# -lt 2 ]]; then
                echo "--keybind requires a value (e.g. '<Super>l' or '<Primary><Alt>l')" >&2
                exit 2
            fi
            KEYBIND="$2"
            shift 2
            ;;
        -h|--help)
            echo "Usage: ./install.sh [--no-extension] [--no-keybind] [--keybind '<Super>l']"
            exit 0
            ;;
        *)
            echo "Unknown option: $1" >&2
            exit 2
            ;;
    esac
done

echo "[1/5] Installing pimp_my_lock to ${BIN_DIR}/pimp_my_lock..."
mkdir -p "${BIN_DIR}"
install -m 755 "${REPO_DIR}/src/pimp_my_lock.py" "${BIN_DIR}/pimp_my_lock"

echo "[2/5] Setting up config at ${CONFIG_FILE} and desktop launcher..."
mkdir -p "${CONFIG_DIR}"
if [[ ! -f "${CONFIG_FILE}" ]]; then
    install -m 644 "${REPO_DIR}/config.example.ini" "${CONFIG_FILE}"
    echo "      Created default config: ${CONFIG_FILE}"
else
    echo "      Keeping existing config: ${CONFIG_FILE}"
fi

mkdir -p "${APP_DIR}"
cat > "${DESKTOP_FILE}" <<EOF
[Desktop Entry]
Type=Application
Name=Pimp My Lock Settings
Comment=Configure your 42 Le Havre lockscreen overlay
Exec=${BIN_DIR}/pimp_my_lock --gui
Icon=system-lock-screen
Terminal=false
Categories=Settings;DesktopSettings;
EOF
chmod 644 "${DESKTOP_FILE}"

if [[ "${INSTALL_EXT}" -eq 1 ]]; then
    echo "[3/5] Installing GNOME Shell top-bar widget (${EXT_UUID})..."
    mkdir -p "$(dirname -- "${EXT_DST}")"
    rm -rf "${EXT_DST}"
    cp -R "${EXT_SRC}" "${EXT_DST}"

    if command -v gnome-extensions >/dev/null 2>&1; then
        if gnome-extensions enable "${EXT_UUID}" >/dev/null 2>&1; then
            gnome-extensions disable lockscreen@42network.org >/dev/null 2>&1 || true
            echo "      Enabled ${EXT_UUID} and disabled lockscreen@42network.org."
            echo "      If updating an already-enabled widget, press Alt+F2, type 'r', Enter to reload."
        else
            echo "      Extension copied. GNOME Shell needs a reload before switching the lock button:"
            echo "        1) Press Alt+F2, type 'r', press Enter (X11 reload, keeps your apps open)"
            echo "        2) Re-run ./install.sh  (or run: gnome-extensions enable ${EXT_UUID} && gnome-extensions disable lockscreen@42network.org)"
        fi
    else
        echo "      gnome-extensions CLI not found; skipped automatic enable."
    fi
else
    echo "[3/5] Skipping GNOME Shell extension (--no-extension)."
fi

if [[ "${INSTALL_KEYBIND}" -eq 1 ]]; then
    echo "[4/5] Configuring GNOME keyboard shortcut (${KEYBIND})..."
    if "${BIN_DIR}/pimp_my_lock" --set-keybind "${KEYBIND}"; then
        true
    else
        echo "      Skipped keybind setup (gsettings unavailable in this environment)."
    fi
else
    echo "[4/5] Skipping GNOME keyboard shortcut (--no-keybind)."
fi

echo "[5/5] Running workstation check..."
"${BIN_DIR}/pimp_my_lock" --check || true

echo ""
echo "Done! Usage (GUI / widget / keybind or CLI):"
if [[ "${INSTALL_KEYBIND}" -eq 1 ]]; then
    echo "  - Lock screen:      Left-click top-bar icon, press ${KEYBIND}, or run pimp_my_lock"
else
    echo "  - Lock screen:      Left-click top-bar icon, or run pimp_my_lock"
fi
echo "  - Preview (5s):     Middle-click top-bar icon, or run pimp_my_lock --preview"
echo "  - Idle screen:      Right-click top-bar icon -> Idle Screen, or run pimp_my_lock --idle (Ctrl+C to exit)"
echo "  - Settings:         Right-click top-bar icon -> Settings..., or run pimp_my_lock --edit / --gui"
if [[ ":${PATH}:" != *":${BIN_DIR}:"* ]]; then
    echo ""
    echo "Optional (for CLI use): add ~/.local/bin to your PATH:"
    echo "  export PATH=\"\$HOME/.local/bin:\$PATH\""
fi
