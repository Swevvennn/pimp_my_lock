#!/usr/bin/env bash
# Zero-sudo installer for pimp_my_lock (42 Le Havre edition)
set -euo pipefail

REPO_DIR="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"
BIN_DIR="${HOME}/.local/bin"
CONFIG_DIR="${XDG_CONFIG_HOME:-${HOME}/.config}/pimp_my_lock"
CONFIG_FILE="${CONFIG_DIR}/config.ini"
EXT_UUID="lockscreen@pimpmylock.sh"
EXT_SRC="${REPO_DIR}/gnome-extension/${EXT_UUID}"
EXT_DST="${HOME}/.local/share/gnome-shell/extensions/${EXT_UUID}"

INSTALL_EXT=1
for arg in "$@"; do
    case "$arg" in
        --no-extension) INSTALL_EXT=0 ;;
        -h|--help)
            echo "Usage: ./install.sh [--no-extension]"
            exit 0
            ;;
        *)
            echo "Unknown option: $arg" >&2
            exit 2
            ;;
    esac
done

echo "[1/4] Installing pimp_my_lock binary to ${BIN_DIR}/pimp_my_lock..."
mkdir -p "${BIN_DIR}"
install -m 755 "${REPO_DIR}/src/pimp_my_lock.py" "${BIN_DIR}/pimp_my_lock"

echo "[2/4] Setting up config at ${CONFIG_FILE}..."
mkdir -p "${CONFIG_DIR}"
if [[ ! -f "${CONFIG_FILE}" ]]; then
    install -m 644 "${REPO_DIR}/config.example.ini" "${CONFIG_FILE}"
    echo "      Created default config: ${CONFIG_FILE}"
else
    echo "      Keeping existing config: ${CONFIG_FILE}"
fi

if [[ "${INSTALL_EXT}" -eq 1 ]]; then
    echo "[3/4] Installing GNOME Shell lock button (${EXT_UUID})..."
    mkdir -p "$(dirname -- "${EXT_DST}")"
    rm -rf "${EXT_DST}"
    cp -R "${EXT_SRC}" "${EXT_DST}"

    if command -v gnome-extensions >/dev/null 2>&1; then
        if gnome-extensions enable "${EXT_UUID}" >/dev/null 2>&1; then
            gnome-extensions disable lockscreen@42network.org >/dev/null 2>&1 || true
            echo "      Enabled ${EXT_UUID} and disabled lockscreen@42network.org."
        else
            echo "      Extension copied. GNOME Shell needs a reload before switching the lock button:"
            echo "        1) Press Alt+F2, type 'r', press Enter (X11 reload, keeps your apps open)"
            echo "        2) Re-run ./install.sh  (or run: gnome-extensions enable ${EXT_UUID} && gnome-extensions disable lockscreen@42network.org)"
        fi
    else
        echo "      gnome-extensions CLI not found; skipped automatic enable."
    fi
else
    echo "[3/4] Skipping GNOME Shell extension (--no-extension)."
fi

echo "[4/4] Running workstation check..."
"${BIN_DIR}/pimp_my_lock" --check || true

echo ""
echo "Done! Next steps:"
echo "  1) Edit your config:   ${BIN_DIR}/pimp_my_lock --edit"
echo "  2) Preview safely:     ${BIN_DIR}/pimp_my_lock --preview"
echo "  3) Lock screen:        ${BIN_DIR}/pimp_my_lock  (or click the top-bar lock icon)"
if [[ ":${PATH}:" != *":${BIN_DIR}:"* ]]; then
    echo ""
    echo "Tip: add ~/.local/bin to your PATH so you can run 'pimp_my_lock' directly:"
    echo "  export PATH=\"\$HOME/.local/bin:\$PATH\""
fi
